# WeChat Exporter

本工具只处理你手动提供的本地微信数据，不联网、不上传、不修改输入目录。

它现在有两条模式：

- 导出目录模式：处理你已经手动导出的聊天文本/媒体目录
- 本地数据库语音模式：在你已经掌握本机 `raw DbKey` 的前提下，离线读取本地微信加密数据库并导出语音

工具本身不负责抓取 `raw DbKey`，只负责在你已经拿到它之后做离线解库和语音导出。

## 运行

```bash
open ./start_wechat_exporter.command
python3 wechat_exporter.py wizard
python3 wechat_exporter.py scan --input ./wechat_export
python3 wechat_exporter.py export --input ./wechat_export --output ./out
python3 wechat_exporter.py export --input ./wechat_export --output ./out --default-view voice
python3 wechat_exporter.py export-raw --input /path/to/xwechat_files/wxid_xxx --output ./raw_out --modified-on 2026-05-17
python3 wechat_exporter.py export-wechat-voices --input "/path/to/Message" --output ./voice_out
python3 wechat_exporter.py list-wechat-db-sessions --db-root "/path/to/db_storage" --raw-db-key-file ~/.wechat_raw_db_key
python3 wechat_exporter.py export-wechat-db-voices --db-root "/path/to/db_storage" --raw-db-key-file ~/.wechat_raw_db_key --output ./db_voice_out --session "人生值得🦆" --session "Echo"
python3 wechat_exporter.py build-index --output ./out
```

也兼容省略 `export` 子命令的形式：

```bash
python3 wechat_exporter.py --input ./wechat_export --output ./out
```

如果你不想记命令，macOS 下可以直接双击根目录里的 `start_wechat_exporter.command`。
它会进入 `wizard` 交互模式，自动判断你给的路径更适合：

- 导出目录解析
- 原始容器目录导出
- 桌面端语音缓存导出
- 本地微信数据库语音导出

## 输出

完整导出会生成：

- `all_messages.jsonl`
- `all_messages.csv`
- `text_messages.csv`
- `voice_messages.csv`
- `unknown_messages.csv`
- `missing_voice_files.csv`
- `unsupported_voice_files.csv`
- `summary.md`
- `index.html`
- `voices/`

CSV 使用 `utf-8-sig`，方便常见表格软件直接打开中文。

## 支持情况

- 聊天记录解析：`.txt`, `.csv`, `.json`, `.html`, `.htm`
- 语音候选：`.amr`, `.silk`, `.mp3`, `.m4a`, `.wav`, `.dat`, `.aac`, `.ogg`, `.opus`, `.caf`, `.3gp`
- 可直接复制播放：`.mp3`, `.m4a`, `.wav`
- 其他音频格式：优先调用本机 `ffmpeg` 转为 `.mp3`

macOS 安装 ffmpeg：

```bash
brew install ffmpeg
```

处理微信原始容器目录时，如果系统里有 `ffprobe`，工具会额外识别没有标准扩展名的音频候选并导出为可播放音频。

如果你要导出聊天里的语音消息缓存（`Message/MessageTemp/*/Audio/*.aud.silk`），先安装：

```bash
python3 -m pip install pilk
```

然后运行：

```bash
python3 wechat_exporter.py export-wechat-voices --input "/Users/you/.../Message" --output ./voice_out
```

如果你要导出本地微信数据库里的语音消息，还需要一份一次性的 Node 依赖安装：

```bash
npm install --prefix ./wechat_exporter/node
```

然后先列出会话，再按会话导出：

```bash
python3 wechat_exporter.py list-wechat-db-sessions \
  --db-root "/Users/you/.../xwechat_files/wxid_xxx/db_storage" \
  --raw-db-key-file ~/.wechat_raw_db_key \
  --only-with-voice

python3 wechat_exporter.py export-wechat-db-voices \
  --db-root "/Users/you/.../xwechat_files/wxid_xxx/db_storage" \
  --raw-db-key-file ~/.wechat_raw_db_key \
  --output ./db_voice_out \
  --session "人生值得🦆" \
  --session "Echo"
```

出于密钥卫生考虑，优先使用下面两种方式，而不是把 key 直接写进命令行：

- `--raw-db-key-file /path/to/key.txt`
- `--raw-db-key-env WECHAT_RAW_DB_KEY`

`export-wechat-db-voices` 会生成：

- `voice_manifest.csv`
- `sessions.csv`
- `summary.md`
- `voices/<username>/*.wav`

当前实现默认输出 `24000 Hz` 单声道 `wav`，适配这次本机实测的微信语音库。

## 限制

- 如果聊天记录只写了“语音消息”但没有可唯一匹配的真实本地语音文件，会进入 `missing_voice_files.csv`，不会假装导出。
- `.dat` 或 `.silk` 如果是加密文件或 ffmpeg 无法识别，会进入 `unsupported_voice_files.csv`。
- 未知导出格式会保留原始内容为 `unknown`；提供真实样例后可以继续增强解析器。
- `export-raw` 只导出两类内容：可读文本、可播放音频。图片、视频、Office/PDF 附件会跳过。
- `export-wechat-voices` 专门处理微信桌面端缓存的 `*.aud.silk` 语音消息，并导出为 `wav`。
- `export-wechat-db-voices` 是高级模式。它需要你先拿到本机微信的 `raw DbKey`，工具不会自动抓 key。
- 出于安全考虑，不建议把 `raw DbKey` 明文写在命令行里；优先使用 `--raw-db-key-file` 或 `--raw-db-key-env`。
- `export-wechat-db-voices` 当前按本机实测格式实现：`page size 4096`、`reserve 80`、`PBKDF2-HMAC-SHA512 / 256000`、`AES-256-CBC`。如果未来微信本地库格式变化，需要再更新。
- `export-wechat-db-voices` 依赖 `Node.js 22+`，因为内部使用了 `node:sqlite` 和 `silk-wasm`。
