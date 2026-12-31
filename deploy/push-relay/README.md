# 阳台花事 Web Push 中转部署

Worker 转发阳台服务器已经加密、签名的请求。免费计划即可开始，VAPID 私钥留在阳台服务器。

## 开通并授权

1. 打开 [Cloudflare 控制台](https://dash.cloudflare.com/)，登录持有 bambooshoot.top 的账号。左栏进入 **Compute (Workers) → Workers & Pages**。如首次使用，按提示选择 **Free**，并登记 workers.dev 子域。
2. 在仓库目录打开 PowerShell，运行 **npx wrangler@4 login**。浏览器显示账号授权时点 **Allow / 允许**。用 **npx wrangler@4 whoami** 确认账号。
3. 在仓库运行 **npx wrangler@4 deploy --config deploy/push-relay/wrangler.toml**。打开 **Workers & Pages → garden-push-relay → Settings → Bindings**，确认存在 **PUSH_RATE_LIMIT**。部署配置会自动创建它，每个 Cloudflare 节点约每分钟 60 次，缺少绑定时不会转发。

## 配置密钥与域名

1. 私下生成一个至少 32 字符的随机密钥。点击 **Workers & Pages → garden-push-relay → Settings → Variables and Secrets → Add**，类型选 **Secret**，名称填 **GARDEN_RELAY_TOKEN**，值填随机密钥，保存并部署。CLI 也可通过 **npx wrangler@4 secret put GARDEN_RELAY_TOKEN --config deploy/push-relay/wrangler.toml** 录入。
2. 优先用 Worker 生成的 workers.dev HTTPS 地址。如云服务器连不上该地址，打开 **Settings → Domains & Routes → Add → Custom Domain**，输入 **push-relay.bambooshoot.top**，保存并等证书就绪。现有网站继续使用 garden.bambooshoot.top。
3. 服务器仅管理员可读的服务环境文件填写 **GARDEN_PUSH_RELAY_URL**（Worker HTTPS 地址，省略路径）和 **GARDEN_PUSH_RELAY_TOKEN**（同一密钥）。密钥不要进入 GitHub、聊天或命令参数。

## 验证、切换和回退

1. 暂时维持 **GARDEN_PUSH_MODE=direct**。使用阳台服务的 Python 环境加载上述变量，运行 **python -m flower_garden.push_relay**。它从云服务器请求 Worker，再由 Worker 请求固定的 FCM 地址。探测时 FCM 根路径返回 404 等非 5xx 状态也能证明网络连通。
2. 探测通过后设置 **GARDEN_PUSH_MODE=worker**，重启 garden-ai。手机进入「设置 → 浏览器推送」，确认显示「Cloudflare Worker 中转」，点击「发送测试推送」。然后关闭或切走网页，从另一账号留言，观察手机实际系统通知。
3. 如需回退，改回 **GARDEN_PUSH_MODE=direct** 并重启 garden-ai。日志仅记发送模式、供应商域名及故障类型。Worker 自己的 404 不会清除设备订阅，推送供应商返回的 404 或 410 才会清理。

[免费额度](https://developers.cloudflare.com/workers/platform/pricing/) · [限流绑定](https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/) · [配置密钥](https://developers.cloudflare.com/workers/configuration/secrets/) · [自定义域名](https://developers.cloudflare.com/workers/configuration/routing/custom-domains/)
