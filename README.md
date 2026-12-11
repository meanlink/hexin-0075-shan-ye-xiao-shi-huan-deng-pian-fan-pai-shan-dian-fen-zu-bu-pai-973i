# 闪页 · 校史幻灯片翻拍闪点分组补拍

桐梁校史室将几十张档案幻灯片按袖袋复印。旧做法在整帧上圈出亮点，长短曝混在一起，补拍遇到同型号别帧会夹错底片；以受闪影响的条区作对照也可能掩盖光密度变化。闪页记录模拟闪点，圈出局部区，使用同帧的无闪对照条校验新底片，然后按局部补拍凭证归档。示例坐标、光密度和读数均为合成数据。

```sh
cp .env.example .env
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:18504/health
docker compose exec -T backend python -m scripts.seed_demo
```

网关、直连 API 和数据库端口为 18504、19504、18004。接口在 `/openapi.json`。Nginx、FastAPI、worker、PostgreSQL 和 Redis 各设探活。JWT、端口、数据库密码及 seed 开关在 `.env`。

| 角色 | 密码 | 操作 |
|---|---|---|
| operator | `operator-hexin-demo` | 登记翻拍闪点并做局部补拍对照 |
| admin | `admin-hexin-demo` | 对最新合格局部凭证签字归档 |
| viewer | `viewer-hexin-demo` | 读帧号、闪点组、底片对照与归档 |

## 翻拍剧本

1. 08:40，从 `SLEEVE-13` 查 `FRAME-ORCHARD` 的两条胶片对照栏。
2. 09:05，提交 18 点合成坐标、闪点间隔和停留时间，计算出左右两个稳定区。
3. 09:15，先锁左区。错帧凭证和左区附近本来受闪点的对照栏都被拒。
4. 09:22，选无闪的边栏 `CTL-BORDER` 验证，第一次光密度 770 偏离 710，记对照失败。
5. 09:35，复拍取光密度 714 且无剩余闪点，确认当前凭证合格。独立管理员签发 `RETAKE-075` 后归档。

坐标、间隔与停留时间在标准化后用 RBF 谱聚类，对候选组数用轮廓系数选择，另以固定扰动重跑的调整兰德指数确认稳定性。结果保留组内点数、矩形和坐标归属。局部补拍每次绑定同一帧、已选区和未经污染的参考条，光密度容差 25、残留闪点最多 1。维护侧读取 `/frames` 与 `/contact-scans`，凭证及归档在扫描单子路由。四组迁移定义原帧、闪点和归档状态。可通过 `backend/requirements.txt`、`uvicorn main:app` 和 `python -m core.queue_worker` 本地开发。许可证见 `LICENSE`。
