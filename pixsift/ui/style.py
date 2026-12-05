"""Shared look for the app: CSS injected once per page run by app.py."""

# Shared look: one graphite ramp and one amber accent (same values as .streamlit/config.toml).
# The tile component (tiles.py) reads the same variables. Spacing on a 4px grid.
CSS = """<style>
:root {--ps-bg:#111214;--ps-raised:#17191C;--ps-line:#2B2E33;--ps-text:#E8E6E1;
  --ps-muted:#9A9893;--ps-accent:#E9A23B;--ps-good:#6FBF95;--ps-bad:#D9776F;
  --ps-r-control:8px;--ps-r-card:12px}
.ps-brand {font-size:22px;font-weight:600;letter-spacing:-0.01em;margin:0}
.ps-sub {color:var(--ps-muted);font-size:14px;margin:4px 0 0}
.ps-path {font-family:'IBM Plex Mono',monospace;font-size:13px;word-break:break-all;
  color:var(--ps-text);background:var(--ps-raised);border:1px solid var(--ps-line);
  border-radius:var(--ps-r-control);padding:8px 12px;margin:4px 0 8px}
.ps-label {color:var(--ps-muted);font-size:13px;margin-bottom:4px}
.ps-card {background:var(--ps-raised);border:1px solid var(--ps-line);
  border-radius:var(--ps-r-card);padding:16px;margin-bottom:8px}
.ps-card.is-current {border-color:var(--ps-accent)}
.ps-head {display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.ps-name {font-weight:500;font-size:15px;word-break:break-all}
.ps-status {font-size:13px;color:var(--ps-muted);white-space:nowrap}
.ps-status::before {content:"";display:inline-block;width:8px;height:8px;border-radius:50%;
  margin-right:8px;background:var(--ps-line);vertical-align:1px}
.ps-status.Hashing::before,.ps-status.Reading::before,.ps-status.Listing::before,
.ps-status.Fingerprinting::before,
.ps-status.Saving::before {background:var(--ps-accent)}
.ps-status.Done::before,.ps-status.Hashed::before,
.ps-status.Read::before {background:var(--ps-good)}
.ps-status.Stopped::before {background:var(--ps-bad)}
.ps-big {font-size:24px;font-weight:500;margin:8px 0 4px;font-variant-numeric:tabular-nums}
.ps-big small {font-size:13px;color:var(--ps-muted);font-weight:400}
.ps-row {display:flex;justify-content:space-between;font-size:13px;color:var(--ps-muted);
  margin-top:8px;font-variant-numeric:tabular-nums}
.ps-bar {height:4px;background:var(--ps-line);border-radius:2px;overflow:hidden;margin-top:4px}
.ps-bar i {display:block;height:100%;background:var(--ps-accent)}
.ps-bar i.full {background:var(--ps-good)}
.ps-now {margin:8px 0 16px}
.ps-facts {display:flex;flex-wrap:wrap;gap:8px 32px;margin:8px 0 16px}
.ps-fact .ps-label {margin:0}
.ps-fact b {display:block;font-size:17px;font-weight:500;word-break:break-all;
  font-variant-numeric:tabular-nums}
.st-key-sel_bar {position:sticky;top:48px;z-index:5;background:var(--ps-bg);padding:8px 0}
[data-testid="stMainBlockContainer"] {padding-top:24px}
[data-testid^="stBaseButton"] {min-height:32px;padding:4px 12px;font-size:14px}
[data-baseweb="select"] > div {min-height:32px;font-size:14px}
.st-key-page_pills {margin-bottom:8px}
</style>"""
