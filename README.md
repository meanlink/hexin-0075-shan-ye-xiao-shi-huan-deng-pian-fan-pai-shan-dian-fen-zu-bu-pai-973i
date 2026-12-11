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

## 换灯箱后的盘级回查与标准灯复读

新灯箱对标准片和同帧无闪边栏产生相同的加性格数偏移；一盘内的灯光变化由随盘标准片的盘头、盘尾读数界定。登记补拍凭证时可随原有 `POST /contact-scans/{id}/proofs` 一并提交 `reel_code`（也接受 `reel_no`/`tray_code`）、`frame_position`、`border_density`、`standard_nominal`、`head_reading`、`tail_reading` 和 `usage_note`（如“当天上展”“今晚归还出借人”）。`measured_density` 仍作为边栏原始密度；未单独给 `border_density` 时自动沿用。

判定使用区间而不是单点：若标准片标称值为 `n`、盘头/盘尾读数为 `h/t`，则灯漂区间为 `[min(h,t)-n, max(h,t)-n]`；边栏原始读数 `b` 对应的原片底值区间为 `[b-(max(h,t)-n), b-(min(h,t)-n)]`。该区间完整落在边栏原底值 `baseline ± 25` 内记为 `signable`，完整落在带外记为 `returned`，跨过 ±25 边界记为 `reread_required`。残留闪点超过 1 仍直接退回。

- `POST /reels/{reel_code}/review`：一次事务读取整盘凭证并批量核签判定，响应含 `total`、`decisions`、`elapsed_ms`、`threshold_ms=400` 和 `within_400ms`；24 张合成数据的实际数据库往返判定为毫秒级。
- `GET /reels/{reel_code}`：返回盘校准、分类计数、每张凭证的校正区间、备注、队列状态和当班名额；`GET /contact-scans/{id}` 的每张凭证也带 `review_state`、`queue_status`、`reread` 与 `reread_requests`。
- `POST /reels/{reel_code}/reread-shifts`（operator/admin）：按 `shift_key` 开标准灯当班名额，例如 `{"shift_key":"2026-12-11-DAY","capacity":1}`。
- `POST /contact-scans/{id}/proofs/{proof_code}/reread-claims` 或 `POST /reels/{reel_code}/reread-claims`：馆员凭 `request_key` 申请最后一个复读位。行级咨询锁与 `request_key`/`proof_code` 唯一约束串行化并发；抢到的申请返回 `201 {"created":true,"grant":...}`，同一 `request_key` 或同一凭证的断线重试返回 `200 {"created":false,...}` 且不新增占位。名额已满时新凭证收到 `409`，其扫描单和盘视图仍显示 `waiting`。另有 `/reread-rosters/{reel_code}/{shift_key}/claims` 别名和会为两张申请都保留可见队列行的 `/reread-requests` 提交接口。
- `POST /reread-requests/{request_id}/resolve`（或扫描单下的 `/proofs/{proof_code}/reread/resolve`）：标准灯复读后提交 `actual_density`；以实读值与原边栏底值按 ±25 核签，通过则凭证变为 `reread_signed`/`pass`，否则变为 `reread_returned`/`control_drift`。已完成请求重复提交返回原结果。
- 处于 `reread_required` 的凭证不能走 `POST /contact-scans/{id}/archive`；即使已抢到当班位但尚未录入实读结果，也仍不能归档。只有复读核签通过或无需复读的 `signable/pass` 凭证才能由独立 admin 签字归档。

迁移 `050_lightbox_reread.sql` 增加 `film_reels`、凭证灯漂/复核字段、`reread_shifts` 和 `reread_requests`；纯判定规格见 `backend/tests/test_lightbox_spec.py`。
