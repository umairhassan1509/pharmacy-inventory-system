# Pakistan medicine registry snapshot

Source workbook published by the Drug Regulatory Authority of Pakistan and linked from Question 41 in the National Assembly record.

- [National Assembly record, page 41](https://www.na.gov.pk/uploads/documents/questions/66b5cbbd92e43_565.pdf#page=41)
- [Source spreadsheet](https://public.dra.gov.pk/8Pfv0wOhtRbgj1w6AhjJLDgiBwPTvWqPbpjHAeyk/c1RHFNGhfc8p0PhnAg2XPpBc4TGXL5vNcsm1NyK4.xlsx)
- Source SHA-256: `48070010c85c6e10af8cd06528bd5569041e242cbd68b9d004fbd8ba6fc45daf`

The snapshot covers registrations from 1 April 2018 to 30 June 2023. The 33,414 source rows contain separate rows for each ingredient in many combination products. The app bundles 25,188 entries across 24,915 registration identifiers. The conversion groups rows by registration number, source product name, registration holder and registration date, removes duplicate ingredient names within each group, and omits explicitly export-only records. Spacing is normalized and numeric registration IDs retain their leading zeroes. Registered variant names are kept as published. Mismatched listings sharing a registration number are kept as separate references.

This historical catalog carries no current registration-status, sale-price, barcode, pack-size or stock guarantees. Inventory records are added explicitly based on the physical pack.

The exact-match disease search for Panadol Tablet (101138), Panadol Extra Tablet (101141),
Panadol Extend Tablet (097070), and Panadol Forte Suspension (108631) uses the indications
published by [Haleon Pakistan](https://www.haleon.pk/our-brands/panadol/).
Other disease matches come from the links recorded on individual inventory products by staff.
The DRAP register itself does not provide disease indications.
