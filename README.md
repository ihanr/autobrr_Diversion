# autobrr_Diversion

自托管的 autobrr Webhook 分流器：按大小规则把种子派给 qBittorrent，并在每个下载器的活动下载达到上限时保留队列。

## 部署

一键安装（会提示你设置 WebUI 管理员密码）：

```bash
git clone https://github.com/ihanr/autobrr_Diversion.git && cd autobrr_Diversion && bash install.sh
```

脚本只在当前目录生成权限为仅当前用户可读的 `.env`，不会提交或上传密码、qB 配置、数据库或日志。

手动部署：

```bash
cp .env.example .env
# 编辑 .env；FERNET_KEY 可用：python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
docker compose up -d --build
```

打开 `http://服务器地址:50000`，用 `ADMIN_PASSWORD` 登录。在“下载器”添加 qb1–qb4，再在“规则”建立字节范围：

- 500 MiB = `524288000`，20 GiB - 1 = `21474836479`，目标 qb1、qb2
- 20 GiB = `21474836480`，280 GiB = `300647710720`，目标 qb3、qb4

每个下载器默认上限填 `5`。当同组都满时，条目保持 `queued`，后台每 10 秒重试；不会把同一 webhook URL 派给多个下载器。

## autobrr 配置

1. 在 autobrr 创建或编辑过滤器，将最小大小设为 `500MiB`、最大大小设为 `280GiB`。
2. 打开过滤器的“动作”页，禁用/删除任何直接发送到 qBittorrent 的旧动作，避免绕过分流器。
3. 新建动作，类型选择 **Webhook**，方法选择 **POST**，Content-Type 选择 **application/json**。
4. 登录分流器仪表板，复制显示的 Webhook 路径；完整地址为 `http://服务器地址:50000` 加上该路径。
5. 将下方 JSON 原样粘贴进 autobrr 的 Payload，保存后用 autobrr 的测试动作验证。仪表板也提供“复制 Payload”按钮。

Payload：

```json
{"release_name":"{{ .TorrentName }}","download_url":"{{ .TorrentUrl }}","indexer":"{{ .IndexerName }}","size_bytes":{{ .Size }} }
```

字段说明：

| 字段 | autobrr 宏 | 用途 | 注意 |
| --- | --- | --- | --- |
| `release_name` | `{{ .TorrentName }}` | 种子发布名称 | 原样保留，用于显示。 |
| `download_url` | `{{ .TorrentUrl }}` | 下载 URL | 原样保留，分流器通过它将种子交给 qB。 |
| `indexer` | `{{ .IndexerName }}` | 来源索引器 | 原样保留，并作为 qBittorrent 分类；例如 `IPT` 会创建/使用 `IPT` 分类。 |
| `size_bytes` | `{{ .Size }}` | 种子大小（字节） | **不要加双引号**；规则按它判断所属大小组。 |
