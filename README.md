# SCADA Bulgaria — Energy System v2

Тази версия е стабилизиран web SCADA интерфейс за GitHub Pages.

- Аналогови стрелкови MW прибори
- АЕЦ Козлодуй блок 5/6
- Производство по източници
- Фасетки за RUN / ALARM / TRIP
- BG / EN
- Фиксирана геометрия без пренареждане на елементите
- Плавно движение на стрелките

Данните в тази версия са демонстрационни и се генерират локално.


## Personal Devices — Tuya Cloud

The **Лични устройства / Personal Devices** page displays temperature, humidity and battery readings for the Dzhulyunitsa and Malta Tuya sensors.

### Secure setup

Tuya credentials must never be stored in GitHub Pages, `app.js`, or any committed file.

1. Deploy `cloudflare-worker.js` as the existing Cloudflare Worker.
2. In Cloudflare Worker Settings → Variables and Secrets, configure:
   - `TUYA_ACCESS_ID` — Tuya Cloud Access ID
   - `TUYA_ACCESS_SECRET` — Tuya Cloud Client Secret (**Secret**)
   - `TUYA_DEVICE_ID` — Dzhulyunitsa sensor device ID
   - `TUYA_MALTA_DEVICE_ID` — Malta sensor device ID
   - Keep the existing `GITHUB_TOKEN` secret for the scheduled collector.
3. The read-only sensor endpoint is `https://YOUR-WORKER.workers.dev/api/devices`.
4. Set `window.MILCHO_HUB_TUYA_API_URL` in `index.html` to that endpoint before publishing.
5. The endpoint permits browser requests from `https://bgmik.github.io` only. If GitHub Pages uses a custom domain, update `ALLOWED_ORIGIN` in the Worker to that exact origin.

The dashboard refreshes every 60 seconds and keeps the last successful values visible if a later request fails. The Worker returns only sensor status values; Tuya credentials and access tokens remain server-side.
