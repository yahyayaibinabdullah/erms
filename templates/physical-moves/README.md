# Move order trip sheets

Copy [move.default.docx](move.default.docx) to `move.custom.docx` in this
directory on each API host. Edit the copy in Microsoft Word. Keep the
supplied file for recovery. The API reads the local copy at print time.
If no copy exists, the API reads the supplied file. An invalid copy stops
printing. Correct it or remove it from the directory.

Keep A4 paper, Arabic first, English second and the page number field.
Keep the space for discrepancies. Keep technical codes left to right.
Do not change the spelling or case of a field. Each field must stay in one
paragraph. Keep the order details outside the two route tables.

| Field | Value |
| --- | --- |
| `{{order}}`, `{{revision}}`, `{{trip}}` | Order number, current instruction revision and trip number |
| `{{worker}}` | Responsible worker |
| `{{printed}}`, `{{zone}}` | Issue time in the working time zone and the zone name |
| `{{pick.address}}`, `{{place.address}}` | Source in the first table and destination in the second. The address includes the Site code. |
| `{{item.code}}`, `{{item.other}}` | Unit and applicable slot, then the opposite address |
| `{{item.note}}`, `{{item.check}}` | Packing instructions and the check mark for recorded work |
| `{{item.barcode}}` | One active unit label. Keep it in a separate paragraph. |

Keep exactly two tables. Each has a group heading, a column heading and
a sample row with all five item fields. Keep the first two rows as repeating
headers. Leave a paragraph after each table. Do not shrink the barcode.
Check a long route in both directions before distribution. Account for
every issued copy when the instructions change. See the
[operating procedure](../../docs/physical-space-operations.md#work-with-a-move-order).
