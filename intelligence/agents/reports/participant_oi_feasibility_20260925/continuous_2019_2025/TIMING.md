# Publication timing and revision evidence

25 September 2026. **Historical availability and original vintages remain unverified.** Downloading a complete observation-date archive cannot reconstruct when an earlier version first became available. No historical publication timestamps are synthesized in the panel.

## Evidence examined

1. The [old NSE post-trade specification](https://archives.nseindia.com/content/press/EOD_FAO.pdf), dated 3 January 2013, lists participant OI at approximately 16:22 on the next day (PDF page 6). The table was visually inspected during the initial audit. It describes the FTP product; it does not certify the public website's historical or current schedule.
2. The current [NSE EOD subscription page](https://www.nseindia.com/static/market-data/eod-historical-data-subscription) links a [newer F&O specification](https://nsearchives.nseindia.com//web/mediaattachment/2025-11/EOD_FAO_20251120105405.pdf). Its file list does **not** include participant OI. Its general EOD statements therefore cannot supply a publication guarantee for this dataset. The downloaded PDF and hash are preserved here.
3. The [NSE derivatives reports page](https://www.nseindia.com/all-reports-derivatives) lists the public participant-OI report but provides no first-publication or revision-vintage field for each historical CSV in the examined material. Focused searches of NSE/NSE Clearing documentation did not establish a historical public-web publication SLA or an original-vintage archive. This is a bounded negative finding, not proof that NSE has no such records internally.
4. Every downloaded CSV has a report observation date, subject to the source defects listed in the coverage audit. It has no publication timestamp. HTTP metadata is preserved separately and is never substituted for one. Under [RFC 9110 section 8.8.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.8.2), `Last-Modified` describes the server's estimate of when the selected representation changed, not its first release. Neither this header nor an ETag reconstructs superseded versions.
5. A fresh retrieval of the **25 September 2026** report succeeded at **15:21:21 UTC / 20:51:21 IST that day**. Its `Last-Modified` was 13:26:03 UTC / 18:56:03 IST. This proves availability by our retrieval time for that report only. It does not establish the first release time, revisions earlier that evening, or a schedule for earlier years. See `current_publication_observation.json` and the original CSV/provenance pair in `../raw/`.

## Research consequence

The proposed two-exchange-session lag may be used only as an explicitly stated assumption in a separately approved diagnostic. It does not establish point-in-time validity, and changing the lag cannot recover an unknown earlier vintage. No predictive study was run in this data audit, and no promotion gate was changed.

To close the historical timing gap, obtain evidence tying report dates and versions to availability: original timestamped captures, a provider's auditable as-of archive, or authoritative publication/revision records spanning the tested period. A general claim that reports normally appear in the evening is insufficient. The precise questions are: when did each vintage first become available, did the schedule change over 2019–2025, and were historical files replaced or corrected?

Prospective timestamped captures could establish future availability bounds and preserve observed versions. They cannot certify the historical period. This task retained a current-day observation but did not install a recurring collector, contact a provider or buy data.

**Decision:** source coverage and arithmetic can be audited now; historical point-in-time certification remains blocked on evidence that the public files examined here do not contain. Further downloads of the same files will not resolve that blocker.
