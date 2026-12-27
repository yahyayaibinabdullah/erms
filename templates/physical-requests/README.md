# Physical request picklist

The system administrator can change the print layout in Microsoft Word.
The picklist uses Arabic first and English second in both interface languages.
Use **وثق** for the Arabic application name and **Wathiq** for the English name.
Names, titles and identifiers keep their original text.

## Change the layout

1. Copy [picklist.default.docx](picklist.default.docx) to a work folder.
   Keep the original file in the installation.
2. Open the copy in Microsoft Word. Change the logo, labels, fonts or spacing.
   Keep A4 portrait, the Arabic labels above the English labels and the
   right-to-left order. Keep the repeated table headings and page numbers.
3. Keep each placeholder in one paragraph. Use the exact names in the tables
   below. Keep both pairs of braces. Use one table row for all item fields.
   Wathiq makes one copy of this row for each physical unit.
4. Accept or reject all tracked changes. Save as a Word document
   (`.docx`). Use embedded images. Remove links to external files, macros,
   embedded objects and fields other than `PAGE` and `NUMPAGES`.
5. Save a backup of the previous custom file. Install the new file as
   `templates/physical-requests/picklist.custom.docx` on each API server.
   Give the service account read access. Limit write access to administrators.
   Replace the file in one operation. Keep this file when you upgrade.
6. Open **Physical requests** → **Staff queue**. Select approved items from
   one request. Select **Create picklist** → **Print picklist**.
   Check a short list and a list with two or more pages. Check Arabic text,
   long titles, addresses, boxes, page numbers and barcodes on paper.
   Close the preview to return to the same selection.

The next preview uses the new file. No restart or catalogue update is necessary.
To restore the standard layout, move the custom file out of this directory.
If the custom file is present and invalid, Wathiq stops the print operation.
Correct the file or restore the backup. If conversion fails, check LibreOffice
and the document conversion limits on the API server. Picklists share
the [LibreOffice workers](../../docs/deployment.md#libreoffice-conversion-pool)
with document previews. Each preview gets a new PDF. Select **Save PDF**
or **Print** in that preview to use the same PDF again.

## Fixed fields

| Placeholder | Value |
| --- | --- |
| `{{request}}` | Request number |
| `{{site}}` | Site name or names |
| `{{worker}}` | Name of the worker who opens the preview |
| `{{recipient}}` | Recipient name or names |
| `{{count}}` | Number of selected items on all pages |
| `{{printed}}` | Date and time of the preview |
| `{{zone}}` | Time zone for the dates on the sheet |

## Repeated row

| Placeholder | Value |
| --- | --- |
| `{{item.stop}}` | Stop number for the current address and box |
| `{{item.address}}` | Current storage address |
| `{{item.box}}` | Current box number or a dash |
| `{{item.title}}` | Title and, for a different physical unit, the requested aggregation number |
| `{{item.number}}` | Physical unit number for manual entry |
| `{{item.barcode}}` | Code 128 image for the unit number, or instructions for manual entry |
| `{{item.window}}` | Start and end of the delivery window |

Keep exactly one `{{item.barcode}}` in its own paragraph in the repeated row.
Allow 55 mm by 9 mm for the image. Word places a temporary image there.
Wathiq inserts each verified barcode at that position in the final PDF.
Do not move the field into a header or a floating text box. Check the
printed numbers against their barcodes after a layout change.
Keep a blank check box for each row. A missing field, an unknown field or
a second item row prevents printing. Use the unit number if the number
contains unsupported characters or the barcode is too wide.

The preview, saved PDF and print operation use the same document. Paper
marks do not update Wathiq. Confirm the collected items in the picklist.
