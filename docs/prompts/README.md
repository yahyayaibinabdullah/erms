# Wathiq agent prompt library

Start with the [project instructions](../../AGENTS.md). For a new feature
specification or a substantial revision, use the first prompt below. The
other prompts help with individual tasks. Each task keeps its existing
scope, approval requirements and safeguards.

| Use this prompt | When to use it |
| --- | --- |
| [Write an illustrated specification](specifications/write-illustrated-specification.md) | Explain a proposed feature, compare options and prepare the design for approval. |
| [Design a user interface](design/create-clickable-mockups.md) | Show how a person completes a task and recovers from an error. |
| [Review SQL independently](verification/review-sql.md) | Give the reviewing agent the SQL, data profile, plans and test results. |
| [Investigate a performance regression](verification/investigate-performance.md) | Compare equivalent runs and isolate the cause of a change. |
| [Verify a browser workflow](verification/verify-browser-workflow.md) | Check the rendered interface, user actions and saved results. |
| [Implement and verify an approved change](implementation/verify-acceptance.md) | Map an approved requirement to the code and evidence that verifies it. |
| [Write technical and operational documentation](documentation/write-operating-guide.md) | Explain how a feature works and how to operate and recover it. |

## Use the specification prompt

In this repository, name the feature, scope and destination folder. For example,

> Write a specification for physical inventory reconciliation in Wathiq.
> Save it in `specs/`. Use the illustrated specification prompt.
> Present the design for approval before implementation.

Outside the repository, copy the [plain text](specifications/write-illustrated-specification.txt)
or upload the [PDF](specifications/write-illustrated-specification.pdf).
Supply the relevant project rules, evidence and decisions with the task.

## Maintain the library

1. Keep the authoritative Markdown file in the folder for its purpose.
   Add the title, current revision, a dated revision history and a **Task**
   section. Keep the prompt instructions together from **Task** to the end.
2. For a revision, update the revision number and record what changed and why.
   Keep previous entries. Link each new prompt in the table above.
3. Keep any plain-text and PDF copies beside the Markdown file with the same
   base name. Update them from **Task** in the same change. Omit library
   metadata, repeated navigation and Markdown formatting from the copy text.
4. Compare the instructions in all formats. Check links, sample files,
   section order and checklist items. Inspect rendered PDF pages and verify
   that the text can be selected.
