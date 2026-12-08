# MIK-HUB — ESO / Bulgaria

This GitHub Pages application is the web implementation of the supplied Windows desktop reference **MIK_HUB.pyw**. The desktop source uses Tkinter; GitHub Pages cannot execute a Windows `.pyw` application directly, so the interface and live-data workflow are ported to HTML, CSS and JavaScript while preserving the MIK-HUB layout and operating logic.

## MIK-HUB control room

- Six analogue needle gauges, in the same order and with the same ranges as the desktop source:
  - System load: 0–10,000 MW
  - Import / export: −4,000 to +4,000 MW
  - BESS + pumps: −5,000 to +5,000 MW
  - Thermal: 0–6,500 MW
  - Hydro + small HPP: 0–3,500 MW
  - Renewables: 0–10,000 MW
- Three-column SCADA layout: generation by source, live ESO load graph and cross-border flows, Kozloduy NPP units 5/6 and Maritsa East 2 units 1–8.
- Header with system frequency, IBEX price, EU ETS/EUA price and local clock.
- Separate News Center, Weather Center and Personal Devices pages.
- Bulgarian / English interface.
- Tuya temperature, humidity and battery readings for Dzhulyunitsa and Malta, refreshed every 60 seconds.

## Live data

GitHub Actions runs `refresh_data.py` every five minutes and publishes `data.json`. Core ESO generation, cross-border flows, load and frequency sources are validated before a new snapshot replaces the previous one. Kozloduy unit values are read from the official NPP site. Maritsa East 2 unit values are read from its official live-data page using Chromium; partial readings are marked as partial, and the last valid readings are retained during temporary source outages.

The IBEX field remains unavailable until an approved official price feed is configured; the dashboard does not relabel an unapproved substitute as an official IBEX quote.

## Tuya Cloud configuration

Tuya credentials must never be stored in GitHub Pages or committed source files.

Configure these Cloudflare Worker variables/secrets:
- `TUYA_ACCESS_ID`
- `TUYA_ACCESS_SECRET` (**Secret**)
- `TUYA_DEVICE_ID` (Dzhulyunitsa)
- `TUYA_MALTA_DEVICE_ID` (Malta)
- Keep the existing `GITHUB_TOKEN` for the scheduled collector.

Set `window.MILCHO_HUB_TUYA_API_URL` in `index.html` to the deployed Worker endpoint ending in `/api/devices`. The Worker returns read-only sensor status values; Tuya credentials and access tokens remain server-side.

## Deployment

The site is published through GitHub Pages from the repository's configured Pages source. Data snapshots are updated by the scheduled GitHub Actions workflow.
