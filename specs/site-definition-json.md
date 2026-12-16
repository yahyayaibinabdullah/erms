# Site definition file, version 2

This file transfers one complete Site between Wathiq installations. See
[SPM-16](physical-records-and-space-management.md#32-site-json-export-and-import--spm-16).

## File limits

Use one UTF-8 JSON object. Do not include a byte order mark, duplicate keys, system
spaces, or fields outside the format. Use JSON integers for counts and ranks.

The format has no space count limit. Export reads a consistent Site in batches.
The output file can exceed the upload limit on the source server. Wathiq never offers a
partial file for download.

The source server sets the download deadline when the export finishes. See
[Site export download period](application-configuration.md#52-content-storage-and-document-viewing-policy).
Keep this setting and the deadline out of the Site file.

The destination uses **Settings → Content and document viewing → Maximum upload size**
(`MAX_UPLOAD_SIZE_BYTES`). The default is 52,428,800 bytes (50 MiB). Check the size of
the Site file and each uploaded replacement file before decoding them. Reject an oversized
file before creating the Site. If necessary, an authorized administrator can change this
shared setting. It also applies to other uploads. Do not split a Site into partial files.

## Example

This example has a Site and one shelf. The administrator chose to include security
levels and leave the Contact User blank.

```json
{
  "format": "wathiq.site",
  "version": 2,
  "levels": ["site", "shelf"],
  "site": "n1",
  "settings": {
    "address": "10 Archive Road", "telephone": "+971 6 000 0000",
    "contact_email": null, "box_usage": "optional", "box_limit": 4,
    "terminal_limit": 12, "loan_days": 4, "reminder_days_before": [3, 1, 0],
    "overdue_reminder_days": 1, "escalation_days": 7
  },
  "security_levels": {"INTERNAL": 1},
  "spaces": [
    {
      "ref": "n1", "parent": null, "type": "site", "code": "ST01",
      "name": "Central Archives", "description": null, "translations": null,
      "storage_order": 1, "security_code": "INTERNAL",
      "deactivated": false, "deactivation_reason": null
    },
    {
      "ref": "n2", "parent": "n1", "type": "shelf", "code": "SH01",
      "name": "Shelf 1", "description": null,
      "translations": {"ar": {"name": "الرف الأول"}},
      "storage_order": 1, "security_code": "INTERNAL",
      "deactivated": true, "deactivation_reason": "Shelf needs repair"
    }
  ]
}
```

All keys in the example are required. A reference starts with an ASCII letter. It can
contain up to 64 letters, digits, underscores, or hyphens. Each reference is unique
within the file. The `site` value identifies the only root in `spaces`. A child refers
to its parent by `ref`. The array can list a child before its parent. Each child must
use the next type in `levels`. The levels must follow the standard space order.
Sibling codes must be unique without regard to letter case. A deactivated space must have a reason.

The `translations` object contains a `name`, a `description`, or both for each supplied
language tag. Each language must be enabled in the destination. Use `null` if no
translations are supplied. Box usage is `required`, `optional`, or `not_used`. A Site
with slots must allow boxes. Limits, intervals, and physical order must be positive
integers. Use `null` for an unspecified terminal capacity. Reminder days and security
ranks can be zero.

## Export choices and matching

The export dialog starts with both boxes clear. Select each reference type to include
it. The choices do not change the source Site.

| Reference | Included in the file | Blank in the file |
| --- | --- | --- |
| Security | Each space has a security code. The `security_levels` object gives the rank of each code used in the file. | Every `security_code` is `null`. The `security_levels` object is empty. |
| Contact User | The `contact_email` field contains the user's account email address. | The `contact_email` field is `null`. |

Wathiq compares the security code and the account email without regard to letter case.
It shows the destination value for each unique match. Select an existing replacement
for a missing or ambiguous match, or cancel. One replacement applies to all occurrences
of a source security code. For blank security, select a shared level or select a level
for an individual space. Each space must have a valid level. Distinct source ranks must
keep their order in the destination. A child's ceiling cannot exceed its parent's
ceiling. The current reminder settings contain intervals. Wathiq determines recipients
locally from requests and assignments. The file contains no list of recipients.

## Review and confirmation

Import creates a new Site with its own levels. If the destination already has the Site
code, enter an unused Site code or cancel. Review the totals, settings, reference matches,
and pages of spaces. Each address starts with the destination Site code.
Review again after a change to the file, choices, or destination references.

The review checks the entire file and shows one page of spaces at a time. The review
token covers the file digest, the selected values and the destination matches.
When the user confirms, Wathiq saves the request and the upload in blocks. The worker
checks the file digest and the review token again. It checks current access, resolves
references, and inserts parents before children in batches.

Confirmation creates the complete Site in one transaction. The new Site is Draft.
Each space receives a local database ID and a new scan identifier. Import keeps the
deactivation flags and reasons. It creates the normal Site grants for the selected
creating role. The local import event records the file references and the new IDs.
The file contains no source grants, occupancy, reservations, labels, or history.


## Import an older file

Wathiq also reads version 1 files. It copies the levels from the former hierarchy
into the new Site. It discards the former hierarchy name, code, and translations.
It retains the names and translations of the Site and its spaces. If the former hierarchy
was deactivated, the Site stays deactivated. The Site keeps its own reason if it already
had one. Otherwise it takes the reason from the former hierarchy.
