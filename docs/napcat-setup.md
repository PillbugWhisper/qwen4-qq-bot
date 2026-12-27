# NapCat + OneBot 11 配置

本项目通过 **NapCatQQ** 接入 QQ。NapCat 负责登录 QQ 并暴露 OneBot 11 接口，`qq_bot.py` 只处理事件和调用本地模型。

> NapCat 的安装包、license 和账号登录流程由 NapCat 项目负责；本仓库不包含 NapCat 二进制或 QQ 账号。

## 1. 安装并登录

1. 从 <https://github.com/NapNeko/NapCatQQ> 获取适合 Windows 的版本（NapCat Shell / 一键包均可）。
2. 按 NapCat 文档启动并打开 WebUI（默认端口 `6099`），用机器人 QQ 扫码登录。
3. 确认 QQ 已登录且机器人账号在线。

如果从命令行启动 NapCat，使用包装入口 `index.js`（它会设置 QQ 资源路径），不要直接运行 `napcat.mjs`：

```powershell
& "D:\NapCat\node.exe" "D:\NapCat\index.js" -q 你的机器人QQ号
```

直接运行 `napcat.mjs` 可能报 QQ `resources\app\versions\...\package.json` 不存在。

## 2. 配置 OneBot 11

在 NapCat WebUI 的“网络配置”中新增：

### HTTP 服务端（机器人发消息用）

- 名称：`local-http`
- 启用：是
- Host：`127.0.0.1`
- 端口：`3000`
- Token：留空（只监听本机时）或设置一个本地 token
- 消息格式：`array`
- 不要暴露到公网

### HTTP 客户端（NapCat 推送事件给机器人）

- 名称：`local-post`
- 启用：是
- URL：`http://127.0.0.1:5700/`
- 消息格式：`array`
- `reportSelfMessage`：`false`（不要上报机器人自己的消息）
- Token：留空或与机器人配置一致

配置写入 NapCat 的 `onebot11_<机器人QQ>.json` 后大概长这样：

```json
{
  "network": {
    "httpServers": [
      {
        "name": "local-http",
        "enable": true,
        "host": "127.0.0.1",
        "port": 3000,
        "token": "",
        "messagePostFormat": "array",
        "debug": false,
        "enableCors": true,
        "enableWebsocket": false
      }
    ],
    "httpClients": [
      {
        "name": "local-post",
        "enable": true,
        "url": "http://127.0.0.1:5700/",
        "messagePostFormat": "array",
        "token": "",
        "debug": false,
        "reportSelfMessage": false
      }
    ],
    "websocketServers": [],
    "websocketClients": []
  }
}
```

`websocketClients` 保持为空即可。如果还启用了其他机器人框架（例如多个 WebSocket 客户端），同一条 QQ 消息可能被多个程序同时接收并重复回复；只保留本项目需要的 HTTP 客户端。

## 3. 验证

机器人进程启动后，确认三个端口都在监听：

```powershell
Get-NetTCPConnection -State Listen |
  Where-Object { $_.LocalPort -in 3000, 5700, 8080, 6099 } |
  Select-Object LocalAddress, LocalPort, OwningProcess
```

- `3000`：NapCat HTTP API
- `5700`：`qq_bot.py` 接收事件
- `8080`：Qwen4 / R1 模型
- `6099`：NapCat WebUI（由 NapCat 自己提供）

在 QQ 私聊机器人发送“你好”，机器人日志应出现：

```text
收到事件: post_type=message message_type=private ...
```

如果没有日志：

1. 确认 `qq_bot.py` 已监听 `5700`。
2. 确认 NapCat 的 HTTP 客户端 URL 以 `/` 结尾。
3. 确认 `reportSelfMessage=false`，并且发送消息的不是机器人自己。
4. 检查 Windows 防火墙是否仍允许本机回环（本机回环一般不需要入站规则）。

## 4. 安全建议

- 只绑定 `127.0.0.1`，不要直接暴露 OneBot 端口到公网。
- 如果在共享网络使用，给 HTTP 服务端和客户端设置 token，并在机器人配置里对应。
- 不要把 `onebot11_*.json`、`webui.json` 或 NapCat 的登录数据库提交到 Git。
- 定期清理 `qq-bot/images/`、`video_cache/`、`video_tmp/`，避免聊天图片长期堆积。
