"""Shared look for the app: CSS injected once per page run by app.py."""

# Shared look: one warm-tinted graphite ramp (OKLCH) and one amber accent. config.toml holds the
# same colours as hex (Streamlit needs hex). Amber marks the main number/action and Keep only.
# The tile component (tiles.py) reads the same variables. Spacing on a 4px grid.
CSS = """<style>
:root {--ps-bg:oklch(18.2% 0.004 72);--ps-raised:oklch(21.3% 0.004 72);
  --ps-line:rgb(255 255 255 / 0.10);--ps-text:oklch(92.5% 0.006 72);
  --ps-muted:oklch(68% 0.006 72);--ps-accent:oklch(76.4% 0.142 72);
  --ps-good:oklch(74.2% 0.101 160);--ps-bad:oklch(67.7% 0.124 26);
  --ps-r-control:8px;--ps-r-card:12px}
.ps-brand {font-size:22px;font-weight:600;margin:0}
.ps-sub {color:var(--ps-muted);font-size:14px;margin:4px 0 0}
.ps-path {font-family:'IBM Plex Mono',monospace;font-size:13px;word-break:break-all;
  color:var(--ps-text);background:var(--ps-raised);
  border-radius:var(--ps-r-control);padding:8px 12px;margin:4px 0 8px}
.ps-card .ps-path,.st-key-scan_box .ps-path,[class*="st-key-qrow_"] .ps-path {background:var(--ps-bg)}
.ps-label {color:var(--ps-muted);font-size:13px;margin-bottom:4px}
/* Raised surfaces instead of borders (dark mode depth). */
.ps-card,.st-key-scan_box,[class*="st-key-qrow_"] {background:var(--ps-raised);
  border:1px solid transparent;border-radius:var(--ps-r-card);padding:16px}
.ps-card {margin-bottom:8px}
.ps-card.is-current {border-color:rgb(255 255 255 / 0.24)}
.ps-head {display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.ps-name {font-weight:500;font-size:15px;word-break:break-all}
.ps-status {font-size:13px;color:var(--ps-muted);white-space:nowrap}
.ps-status::before {content:"";display:inline-block;width:8px;height:8px;border-radius:50%;
  margin-right:8px;background:var(--ps-line);vertical-align:1px}
.ps-status.Hashing::before,.ps-status.Reading::before,.ps-status.Listing::before,
.ps-status.Fingerprinting::before,
.ps-status.Saving::before {background:var(--ps-text)}
.ps-status.Done::before,.ps-status.Hashed::before,
.ps-status.Read::before {background:var(--ps-good)}
.ps-status.Stopped::before {background:var(--ps-bad)}
.ps-big {font-size:24px;font-weight:500;margin:8px 0 4px;font-variant-numeric:tabular-nums}
.ps-big small {font-size:13px;color:var(--ps-muted);font-weight:400}
.ps-row {display:flex;justify-content:space-between;font-size:13px;color:var(--ps-muted);
  margin-top:8px;font-variant-numeric:tabular-nums}
.ps-bar {height:4px;background:var(--ps-line);border-radius:2px;overflow:hidden;margin-top:4px}
.ps-bar i {display:block;height:100%;background:var(--ps-text)}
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
.st-key-confirm_delete button {color:var(--ps-bad)}
.ps-hero {font-size:48px;font-weight:600;line-height:1.1;color:var(--ps-accent);margin:8px 0 4px;
  font-variant-numeric:tabular-nums}
.ps-lead {font-size:17px;margin:0 0 16px}
</style>"""
