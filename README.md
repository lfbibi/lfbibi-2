# lfbibi-2 — Route64 隧道转 edgetunnel 节点

把一条 [Route64](https://route64.org) WireGuard IPv6 隧道（例如东京 TYO1）
转换成一个 VLESS-over-WebSocket 节点，能直接放进 edgetunnel 后台
（`https://10000.lfbibibi.cv/admin`）的「自定义优选」里使用。

## 为什么需要转换

Route64 给的是 WireGuard 隧道（UDP），隧道内只有 IPv6 地址。
edgetunnel 跑在 Cloudflare Workers 上，没有 UDP/TUN，链式代理只认
`sstp://` / `socks5://` / `http://` 这类 TCP 代理，所以 WireGuard
配置**不能直接**填进自定义优选。

本仓库的容器做中间转换：

```
客户端 ──VLESS+WS+TLS──▶ 本容器（sing-box + Caddy）
                              │ IPv6 目标
                              ▼ WireGuard (UDP)
                         Route64 PoP ──▶ 目标站（东京 IPv6 出口）
                              │ IPv4 目标
                              ▼ 直连（本机出口，兜底）
```

- IPv6 目标走隧道，出口是 Route64 的 IPv6（东京）。
- DNS 优先 IPv6 且经隧道解析，双栈站点走东京出口。
- IPv4-only 站点走本机直连兜底（隧道没有 IPv4，不兜底就打不开）；
  设 `IPV4_FALLBACK=block` 可改成纯 IPv6 节点。
- 根路径 `/` 返回静态 `hello`（平台健康检查 + 伪装面），
  节点只认 `WS_PATH` + `NODE_UUID`。

## 配置（全部走环境变量，仓库里不存任何密钥）

| 变量 | 说明 |
|---|---|
| `WG_PRIVATE_KEY` | WireGuard 客户端私钥（Route64 Raw Config 里的 `PrivateKey`，或自备密钥对的私钥） |
| `WG_ADDRESS` | 隧道地址，如 `2a11:6c7:xxxx:xxxx::2/64` |
| `WG_PEER_PUBLIC_KEY` | Route64 服务端公钥（Raw Config 里的 `PublicKey`） |
| `WG_ENDPOINT_HOST` | Route64 PoP 端点 IPv4（Raw Config 里 `Endpoint` 的主机部分） |
| `WG_ENDPOINT_PORT` | Route64 PoP 端点 UDP 端口 |
| `NODE_UUID` | 本节点 VLESS UUID（自己生成一个） |
| `PORT` | 容器监听端口，默认 `8080`（平台分配优先） |
| `WS_PATH` | WebSocket 路径，默认 `/ws-r64jp` |
| `IPV4_FALLBACK` | `direct`（默认）或 `block` |

⚠️ `WG_PRIVATE_KEY` 和 `NODE_UUID` 都是凭据：只填部署平台的环境变量，
不要提交进仓库、不要贴进聊天或公开清单。

## 部署

镜像由 GitHub Actions 自动构建：`ghcr.io/lfbibi/lfbibi-2:latest`

任意能跑 Docker 容器、给 HTTPS 入口的平台都可以（例如 Hostly）：
新建服务 → 镜像填上面地址 → 容器端口与 `PORT` 对齐 → 按上表填环境变量 → 部署。
也支持把同样的 `KEY=VALUE` 写成 `.env` 文件挂载到容器 `/app/.env`
（例如 Hostly 的 Files 上传），真实环境变量优先于文件值。
根路径返回 `hello` 即起来了。

本地 / VPS：复制 `.env.example` 为 `.env` 填好，`docker compose up -d`。

## 放进 edgetunnel 自定义优选

生成节点行（输出含 UUID，不要公开）：

```bash
NODE_HOST=<部署后的公开域名> NODE_UUID=<你的UUID> \
  python3 scripts/gen_node_line.py
# vless://<uuid>@<域名>:443?...&type=ws&path=%2Fws-r64jp#TG灵风-日本-Route64东京
```

把这一行追加进 edgetunnel 后台「自定义优选」，保存后在客户端刷新订阅，
连上查出口 IP：IPv6 应显示 Route64 东京地址段。

## 边界

- 出口成色：Route64 是机房 IPv6，不是住宅 IP；适合要日本 IPv6 出口的场景，
  不替代家宽线。
- 单隧道单出口：Route64 账号一条 tunnel 就是一个出口，换 PoP 要新建 tunnel
  并改环境变量重新部署。
- 平台免费额度、休眠策略会影响可用性；重要用途建议双平台互备。
