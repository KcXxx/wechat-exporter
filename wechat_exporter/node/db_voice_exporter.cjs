#!/usr/bin/env node

const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const crypto = require("node:crypto");
const { DatabaseSync } = require("node:sqlite");
const { decode } = require("silk-wasm");

const PAGE_SIZE = 4096;
const RESERVE_SIZE = 80;
const PBKDF2_ITERATIONS = 256000;
const DEFAULT_SAMPLE_RATE = 24000;

function parseArgs(argv) {
  const args = { sessions: [] };
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (token === "--db-root") {
      args.dbRoot = argv[++index];
    } else if (token === "--raw-db-key") {
      args.rawDbKey = argv[++index];
    } else if (token === "--output") {
      args.output = argv[++index];
    } else if (token === "--session") {
      args.sessions.push(argv[++index]);
    } else if (token === "--sample-rate") {
      args.sampleRate = Number(argv[++index]);
    } else if (token === "--contains") {
      args.contains = argv[++index];
    } else if (token === "--only-with-voice") {
      args.onlyWithVoice = true;
    } else if (token === "--keep-decrypted-temp") {
      args.keepDecryptedTemp = true;
    } else {
      throw new Error(`Unknown argument: ${token}`);
    }
  }
  return args;
}

function ensureDir(dirPath) {
  fs.mkdirSync(dirPath, { recursive: true });
  return dirPath;
}

function csvEscape(value) {
  const text = String(value ?? "");
  if (/[",\n\r]/.test(text)) {
    return `"${text.replace(/"/g, "\"\"")}"`;
  }
  return text;
}

function writeCsv(filePath, fieldnames, rows) {
  const lines = [fieldnames.join(",")];
  for (const row of rows) {
    lines.push(fieldnames.map((name) => csvEscape(row[name] ?? "")).join(","));
  }
  fs.writeFileSync(filePath, `\ufeff${lines.join("\n")}\n`, "utf8");
}

function sanitizeName(value, fallback = "unknown") {
  const cleaned = String(value || "")
    .replace(/[\\/:*?"<>|\r\n\t]+/g, "_")
    .replace(/\s+/g, "_")
    .replace(/^[ ._]+|[ ._]+$/g, "");
  return cleaned.slice(0, 120) || fallback;
}

function formatTimestamp(value) {
  const numeric = Number(value || 0);
  if (!Number.isFinite(numeric) || numeric <= 0) {
    return { iso: "", stem: "unknown_time" };
  }
  const millis = numeric > 1e12 ? numeric : numeric * 1000;
  const date = new Date(millis);
  const pad = (part) => String(part).padStart(2, "0");
  const iso = `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
  const stem = `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}_${pad(date.getHours())}${pad(date.getMinutes())}${pad(date.getSeconds())}`;
  return { iso, stem };
}

function makeWav(pcmData, sampleRate) {
  const channelCount = 1;
  const bitsPerSample = 16;
  const blockAlign = channelCount * bitsPerSample / 8;
  const byteRate = sampleRate * blockAlign;
  const buffer = Buffer.alloc(44 + pcmData.length);
  buffer.write("RIFF", 0, "ascii");
  buffer.writeUInt32LE(36 + pcmData.length, 4);
  buffer.write("WAVE", 8, "ascii");
  buffer.write("fmt ", 12, "ascii");
  buffer.writeUInt32LE(16, 16);
  buffer.writeUInt16LE(1, 20);
  buffer.writeUInt16LE(channelCount, 22);
  buffer.writeUInt32LE(sampleRate, 24);
  buffer.writeUInt32LE(byteRate, 28);
  buffer.writeUInt16LE(blockAlign, 32);
  buffer.writeUInt16LE(bitsPerSample, 34);
  buffer.write("data", 36, "ascii");
  buffer.writeUInt32LE(pcmData.length, 40);
  Buffer.from(pcmData).copy(buffer, 44);
  return buffer;
}

function deriveEncKey(rawDbKey, dbBuffer) {
  const salt = dbBuffer.subarray(0, 16);
  return crypto.pbkdf2Sync(rawDbKey, salt, PBKDF2_ITERATIONS, 32, "sha512");
}

function decryptDbFile(srcPath, dstPath, rawDbKey) {
  const encrypted = fs.readFileSync(srcPath);
  const encKey = deriveEncKey(rawDbKey, encrypted);
  const chunks = [];
  const pageCount = Math.ceil(encrypted.length / PAGE_SIZE);

  for (let pageIndex = 0; pageIndex < pageCount; pageIndex += 1) {
    const offset = pageIndex * PAGE_SIZE;
    const page = encrypted.subarray(offset, Math.min(offset + PAGE_SIZE, encrypted.length));
    if (page.length === 0) {
      continue;
    }
    if (pageIndex === 0) {
      const cipherText = page.subarray(16, page.length - RESERVE_SIZE);
      const iv = page.subarray(page.length - RESERVE_SIZE, page.length - RESERVE_SIZE + 16);
      const decipher = crypto.createDecipheriv("aes-256-cbc", encKey, iv);
      decipher.setAutoPadding(false);
      chunks.push(
        Buffer.concat([
          Buffer.from("SQLite format 3\0", "binary"),
          decipher.update(cipherText),
          decipher.final(),
          page.subarray(page.length - RESERVE_SIZE),
        ]),
      );
    } else {
      const cipherText = page.subarray(0, page.length - RESERVE_SIZE);
      const iv = page.subarray(page.length - RESERVE_SIZE, page.length - RESERVE_SIZE + 16);
      const decipher = crypto.createDecipheriv("aes-256-cbc", encKey, iv);
      decipher.setAutoPadding(false);
      chunks.push(
        Buffer.concat([
          decipher.update(cipherText),
          decipher.final(),
          page.subarray(page.length - RESERVE_SIZE),
        ]),
      );
    }
  }

  ensureDir(path.dirname(dstPath));
  fs.writeFileSync(dstPath, Buffer.concat(chunks));
}

function decryptWalFile(dbPath, walPath, outWalPath, rawDbKey) {
  if (!fs.existsSync(walPath)) {
    return;
  }
  const wal = fs.readFileSync(walPath);
  const dbBuffer = fs.readFileSync(dbPath);
  const encKey = deriveEncKey(rawDbKey, dbBuffer);
  const header = wal.subarray(0, 32);
  const frameSize = 24 + PAGE_SIZE;
  const chunks = [header];

  for (let offset = 32; offset + frameSize <= wal.length; offset += frameSize) {
    const frameHeader = wal.subarray(offset, offset + 24);
    const page = wal.subarray(offset + 24, offset + 24 + PAGE_SIZE);
    const cipherText = page.subarray(0, PAGE_SIZE - RESERVE_SIZE);
    const iv = page.subarray(PAGE_SIZE - RESERVE_SIZE, PAGE_SIZE - RESERVE_SIZE + 16);
    const decipher = crypto.createDecipheriv("aes-256-cbc", encKey, iv);
    decipher.setAutoPadding(false);
    const plain = Buffer.concat([
      decipher.update(cipherText),
      decipher.final(),
      page.subarray(PAGE_SIZE - RESERVE_SIZE),
    ]);
    chunks.push(frameHeader, plain);
  }

  ensureDir(path.dirname(outWalPath));
  fs.writeFileSync(outWalPath, Buffer.concat(chunks));
}

function stageDatabases(dbRoot, rawDbKey, keepDecryptedTemp) {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "wechat_db_voice_"));
  const targets = [
    "session/session.db",
    "contact/contact.db",
    "message/media_0.db",
  ];

  try {
    for (const relativePath of targets) {
      const srcPath = path.join(dbRoot, relativePath);
      if (!fs.existsSync(srcPath)) {
        throw new Error(`Missing database file: ${srcPath}`);
      }
      const dstPath = path.join(tmpRoot, relativePath);
      decryptDbFile(srcPath, dstPath, rawDbKey);
      decryptWalFile(srcPath, `${srcPath}-wal`, `${dstPath}-wal`, rawDbKey);
    }
    return {
      tempRoot: tmpRoot,
      keepDecryptedTemp,
      sessionDb: path.join(tmpRoot, "session", "session.db"),
      contactDb: path.join(tmpRoot, "contact", "contact.db"),
      mediaDb: path.join(tmpRoot, "message", "media_0.db"),
    };
  } catch (error) {
    if (!keepDecryptedTemp) {
      fs.rmSync(tmpRoot, { recursive: true, force: true });
    }
    throw error;
  }
}

function closeDb(db) {
  if (db) {
    db.close();
  }
}

function pickDisplayName(contactRow, username) {
  return contactRow?.remark || contactRow?.nickName || contactRow?.alias || username;
}

function loadSessionEntries(paths) {
  const sessionDb = new DatabaseSync(paths.sessionDb);
  const contactDb = new DatabaseSync(paths.contactDb);
  const mediaDb = new DatabaseSync(paths.mediaDb);

  try {
    const activeSessions = new Map();
    for (const row of sessionDb.prepare(`
      SELECT username, last_timestamp
      FROM SessionTable
      ORDER BY sort_timestamp DESC, last_timestamp DESC
    `).all()) {
      activeSessions.set(row.username, {
        username: row.username,
        lastTimestamp: row.last_timestamp || 0,
        isActiveSession: true,
      });
    }

    const contactByUsername = new Map();
    for (const row of contactDb.prepare(`
      SELECT username, alias, remark, nick_name
      FROM contact
    `).all()) {
      contactByUsername.set(row.username, {
        username: row.username,
        alias: row.alias || "",
        remark: row.remark || "",
        nickName: row.nick_name || "",
      });
    }

    const voiceCounts = new Map();
    for (const row of mediaDb.prepare(`
      SELECT n.user_name AS username, COUNT(*) AS voice_count
      FROM VoiceInfo v
      JOIN Name2Id n ON n.rowid = v.chat_name_id
      GROUP BY n.user_name
    `).all()) {
      voiceCounts.set(row.username, Number(row.voice_count || 0));
      if (!activeSessions.has(row.username)) {
        activeSessions.set(row.username, {
          username: row.username,
          lastTimestamp: 0,
          isActiveSession: false,
        });
      }
    }

    const entries = [];
    for (const session of activeSessions.values()) {
      const contact = contactByUsername.get(session.username) || {
        username: session.username,
        alias: "",
        remark: "",
        nickName: "",
      };
      entries.push({
        username: session.username,
        displayName: pickDisplayName(contact, session.username),
        alias: contact.alias,
        remark: contact.remark,
        nickName: contact.nickName,
        lastTimestamp: session.lastTimestamp,
        voiceCount: voiceCounts.get(session.username) || 0,
        isActiveSession: session.isActiveSession,
      });
    }

    entries.sort((left, right) => {
      if (right.voiceCount !== left.voiceCount) {
        return right.voiceCount - left.voiceCount;
      }
      if (right.lastTimestamp !== left.lastTimestamp) {
        return right.lastTimestamp - left.lastTimestamp;
      }
      return left.displayName.localeCompare(right.displayName, "zh-Hans-CN");
    });
    return entries;
  } finally {
    closeDb(sessionDb);
    closeDb(contactDb);
    closeDb(mediaDb);
  }
}

function resolveSessions(entries, queries) {
  const resolved = [];
  const seen = new Set();

  for (const query of queries) {
    const trimmed = String(query || "").trim();
    if (!trimmed) {
      continue;
    }
    const candidates = entries
      .map((entry) => {
        let score = -1;
        if (entry.username === trimmed) {
          score = 100;
        } else if (entry.displayName === trimmed) {
          score = 90;
        } else if (entry.remark === trimmed) {
          score = 80;
        } else if (entry.nickName === trimmed) {
          score = 70;
        } else if (entry.alias === trimmed) {
          score = 60;
        }
        if (score >= 0) {
          score += entry.isActiveSession ? 5 : 0;
          score += entry.voiceCount > 0 ? 5 : 0;
          return { entry, score };
        }
        return null;
      })
      .filter(Boolean)
      .sort((left, right) => right.score - left.score);

    if (candidates.length === 0) {
      throw new Error(`Session not found: ${trimmed}`);
    }

    const topScore = candidates[0].score;
    const best = candidates.filter((item) => item.score === topScore);
    if (best.length > 1) {
      const details = best
        .map((item) => `${item.entry.displayName} [${item.entry.username}]`)
        .join(", ");
      throw new Error(`Ambiguous session '${trimmed}': ${details}`);
    }

    const chosen = best[0].entry;
    if (!seen.has(chosen.username)) {
      seen.add(chosen.username);
      resolved.push({ ...chosen, query: trimmed });
    }
  }

  return resolved;
}

async function exportVoices(paths, outputDir, sessions, sampleRate) {
  const mediaDb = new DatabaseSync(paths.mediaDb);
  ensureDir(outputDir);
  const voicesDir = ensureDir(path.join(outputDir, "voices"));
  const rows = [];
  const perSession = [];
  let exportedFiles = 0;
  let failedFiles = 0;

  try {
    const nameIdStmt = mediaDb.prepare("SELECT rowid AS name_id FROM Name2Id WHERE user_name = ?");
    const voiceStmt = mediaDb.prepare(`
      SELECT
        CAST(create_time AS TEXT) AS create_time,
        CAST(local_id AS TEXT) AS local_id,
        CAST(svr_id AS TEXT) AS svr_id,
        voice_data,
        data_index
      FROM VoiceInfo
      WHERE chat_name_id = ?
      ORDER BY create_time ASC, local_id ASC, svr_id ASC
    `);

    for (const session of sessions) {
      const nameRow = nameIdStmt.get(session.username);
      if (!nameRow) {
        throw new Error(`Voice index missing for session: ${session.username}`);
      }
      const sessionRows = voiceStmt.all(nameRow.name_id);
      const targetDir = ensureDir(path.join(voicesDir, session.username));
      let sessionExported = 0;
      let sessionFailed = 0;

      for (const row of sessionRows) {
        const timestamp = formatTimestamp(row.create_time);
        const baseName = [
          timestamp.stem,
          String(row.local_id ?? 0),
          String(row.svr_id ?? 0),
        ].join("__");
        const targetPath = path.join(targetDir, `${sanitizeName(baseName, "voice")}.wav`);
        const record = {
          query: session.query,
          username: session.username,
          display_name: session.displayName,
          remark: session.remark,
          nick_name: session.nickName,
          alias: session.alias,
          create_time: String(row.create_time ?? ""),
          create_time_iso: timestamp.iso,
          local_id: String(row.local_id ?? ""),
          svr_id: String(row.svr_id ?? ""),
          data_index: String(row.data_index ?? ""),
          exported_path: targetPath,
          duration_ms: "",
          sample_rate: String(sampleRate),
          size_bytes: "",
          conversion_status: "",
          error_message: "",
        };

        try {
          const decoded = await decode(row.voice_data, sampleRate);
          const wav = makeWav(decoded.data, sampleRate);
          fs.writeFileSync(targetPath, wav);
          record.duration_ms = String(decoded.duration || "");
          record.size_bytes = String(wav.length);
          record.conversion_status = "converted";
          exportedFiles += 1;
          sessionExported += 1;
        } catch (error) {
          record.conversion_status = "failed";
          record.error_message = String(error?.message || error);
          failedFiles += 1;
          sessionFailed += 1;
        }

        rows.push(record);
      }

      perSession.push({
        query: session.query,
        username: session.username,
        displayName: session.displayName,
        exported: sessionExported,
        failed: sessionFailed,
      });
    }

    writeCsv(
      path.join(outputDir, "voice_manifest.csv"),
      [
        "query",
        "username",
        "display_name",
        "remark",
        "nick_name",
        "alias",
        "create_time",
        "create_time_iso",
        "local_id",
        "svr_id",
        "data_index",
        "exported_path",
        "duration_ms",
        "sample_rate",
        "size_bytes",
        "conversion_status",
        "error_message",
      ],
      rows,
    );

    writeCsv(
      path.join(outputDir, "sessions.csv"),
      ["query", "username", "display_name", "exported", "failed"],
      perSession.map((item) => ({
        query: item.query,
        username: item.username,
        display_name: item.displayName,
        exported: String(item.exported),
        failed: String(item.failed),
      })),
    );

    const summaryLines = [
      "# WeChat DB Voice Export Summary",
      "",
      `- DB root: ${paths.originalDbRoot}`,
      `- Exported files: ${exportedFiles}`,
      `- Failed files: ${failedFiles}`,
      `- Sample rate: ${sampleRate}`,
      "",
      "## Sessions",
      "",
      ...perSession.map(
        (item) => `- ${item.displayName} [${item.username}]: exported ${item.exported}, failed ${item.failed}`,
      ),
    ];
    fs.writeFileSync(path.join(outputDir, "summary.md"), `${summaryLines.join("\n")}\n`, "utf8");

    return {
      outputDir,
      exportedFiles,
      failedFiles,
      sessions: perSession,
    };
  } finally {
    closeDb(mediaDb);
  }
}

function filterEntries(entries, contains, onlyWithVoice) {
  const keyword = contains ? String(contains).trim().toLowerCase() : "";
  return entries.filter((entry) => {
    if (onlyWithVoice && entry.voiceCount <= 0) {
      return false;
    }
    if (!keyword) {
      return true;
    }
    const haystack = [
      entry.displayName,
      entry.username,
      entry.remark,
      entry.nickName,
      entry.alias,
    ].join("\n").toLowerCase();
    return haystack.includes(keyword);
  });
}

async function run() {
  const [command, ...argv] = process.argv.slice(2);
  if (!command) {
    throw new Error("Missing command.");
  }
  const args = parseArgs(argv);
  if (!args.dbRoot || !args.rawDbKey) {
    throw new Error("Both --db-root and --raw-db-key are required.");
  }
  const rawDbKey = Buffer.from(String(args.rawDbKey).trim(), "hex");
  if (rawDbKey.length !== 32) {
    throw new Error("Expected --raw-db-key to be a 64-character hex string.");
  }

  const staged = stageDatabases(path.resolve(args.dbRoot), rawDbKey, Boolean(args.keepDecryptedTemp));
  staged.originalDbRoot = path.resolve(args.dbRoot);

  try {
    const entries = loadSessionEntries(staged);
    if (command === "list-sessions") {
      const filtered = filterEntries(entries, args.contains, Boolean(args.onlyWithVoice));
      process.stdout.write(JSON.stringify({
        dbRoot: staged.originalDbRoot,
        totalSessions: entries.length,
        matchedSessions: filtered.length,
        sessions: filtered,
      }));
      return;
    }

    if (command === "export-voices") {
      if (!args.output) {
        throw new Error("Missing --output.");
      }
      if (!args.sessions.length) {
        throw new Error("Provide at least one --session.");
      }
      const sessions = resolveSessions(entries, args.sessions);
      const result = await exportVoices(
        staged,
        path.resolve(args.output),
        sessions,
        Number(args.sampleRate || DEFAULT_SAMPLE_RATE),
      );
      process.stdout.write(JSON.stringify(result));
      return;
    }

    throw new Error(`Unknown command: ${command}`);
  } finally {
    if (!staged.keepDecryptedTemp) {
      fs.rmSync(staged.tempRoot, { recursive: true, force: true });
    }
  }
}

run().catch((error) => {
  process.stderr.write(`${String(error?.message || error)}\n`);
  process.exit(1);
});
