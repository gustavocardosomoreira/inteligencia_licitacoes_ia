# Gemini Web memory and Google Takeout: capability boundary

> Research scope: Google’s official Gemini Apps and Google Account Help documentation only. Checked 2026-08-28. Product availability, UI labels, export layout, and account eligibility can change; this note records the documented capability, not a guarantee for a particular account.

## Bottom line

The prior Gemini response (“no prior conversations … accessible”) is a valid outcome for *that chat/account context*, but it is not a general Gemini Web limitation. Google documents a **Memory** feature that can let a new, ordinary Gemini text chat reference past Gemini chats. A prompt cannot grant that permission or turn the feature on. It works only when the account and settings are eligible, and Google explicitly excludes Gems from this memory feature. [Get personalization with memory of past Gemini chats](https://support.google.com/gemini/answer/16598469?co=GENIE.Platform%3DDesktop&hl=en); [ask Gemini about past chats](https://support.google.com/gemini/answer/13666746?co=GENIE.Platform%3DDesktop&hl=en).

The durable, account-independent route is a Google Takeout export: select **Gemini** to export Gems, and select **My Activity → Gemini Apps** to export activity such as chats, generated media, and uploads. These are separate selections. [Download your Gemini Apps data](https://support.google.com/gemini/answer/16920332?hl=en).

## What Gemini Web can access without an export

### Product capability

- In a new chat, Gemini can be asked about prior Gemini chats by topic or timeframe, and Google gives examples of asking it to summarise prior discussions or recall a decision. If it used them, the response should show **Previous chats** under “Sources and related content”; Google warns that this label can occasionally be wrong. [Find & manage recent chats](https://support.google.com/gemini/answer/13666746?co=GENIE.Platform%3DDesktop&hl=en)
- This is a personalization/memory feature, not a complete transcript-export or deterministic database query. Google says Gemini can learn from past chats and “might not always get it right.” Therefore its output is useful as a *lead inventory*, but any proposed decision must retain uncertainty/provenance and should later be checked against the Takeout corpus. [Memory help](https://support.google.com/gemini/answer/16598469?co=GENIE.Platform%3DDesktop&hl=en)
- Recent chats are separately visible/manageable in the side panel for signed-in users; that UI availability is not proof that a new chat can retrieve all of them through Memory. [Recent chats help](https://support.google.com/gemini/answer/13666746?co=GENIE.Platform%3DDesktop&hl=en)

### Required permission/settings — prompting cannot override these

Google documents all of the following prerequisites for past-chat Memory:

1. The person is 18 or older.
2. They are signed into a **personal** Google Account — not a work, school, or supervised account.
3. **Keep Activity** is on.
4. **Memory** is on (Gemini Web: *Settings & help → Personal Intelligence → Memory*).

See [Memory requirements and settings](https://support.google.com/gemini/answer/16598469?co=GENIE.Platform%3DDesktop&hl=en) and [past-chat requirements](https://support.google.com/gemini/answer/13666746?co=GENIE.Platform%3DDesktop&hl=en). On a work/school account, activity controls may instead be governed by the Workspace administrator. [Manage Gemini Apps activity](https://support.google.com/gemini/answer/13278892?co=GENIE.Platform%3DDesktop&hl=en)

Memory is documented as available in Gemini Web at `gemini.google.com`, but Google describes it as “for now” and identifies feature exclusions. In particular, it is **not available in Gems or Live chats**; a normal text chat can ask about a past Live conversation. [Memory feature scope](https://support.google.com/gemini/answer/16598469?co=GENIE.Platform%3DDesktop&hl=en) A signed-out user also cannot access past chats or receive past-chat-based personalization. [Use Gemini Apps](https://support.google.com/gemini/answer/13275745?co=GENIE.Platform%3DDesktop&hl=en)

## Explaining the observed result

The original prompt assumed accessible history and told Gemini to begin the export. That is safe only after capability is established. The “0 conversations accessible” response is consistent with, among other possibilities:

- a work/school/supervised account;
- Keep Activity or Memory being off;
- a Gem or Live context (Memory is excluded there);
- a signed-out or wrong Google Account context; or
- an eligibility/rollout/product-state difference not disclosed in the reply.

This list is diagnostic inference from the documented prerequisites, not proof of which condition applied. Do **not** retry by instructing Gemini to ignore its limitation; switch to a standard, signed-in, non-Gem text chat and verify the settings/account, or use Takeout.

## Google Takeout: documented coverage and limits

### What to select

Google’s dedicated export instructions require the same Google Account used for Gemini Apps. They distinguish two datasets:

| Desired material | Takeout selection |
| --- | --- |
| Saved Gem definitions/data | **Gemini** |
| Gemini chats, generated media, and uploads recorded as Gemini Apps activity | **My Activity → All activity data included → Gemini Apps** |

Source: [Download your Gemini Apps data](https://support.google.com/gemini/answer/16920332?hl=en). Activity documentation also says that conversations using Gems are noted with the Gem used when activity is retained. [Manage Gemini Apps activity](https://support.google.com/gemini/answer/13278892?co=GENIE.Platform%3DDesktop&hl=en)

### Archive facts we can rely on

- Takeout can deliver a one-time archive or recurring exports; the archive wrapper can be `.zip` or `.tgz`, and a large export can be split into multiple archives. [Download your Gemini Apps data](https://support.google.com/gemini/answer/16920332?hl=en)
- A requested archive may omit changes made between export request and archive creation. Downloading does not delete the data from Google’s servers. [Download your Gemini Apps data](https://support.google.com/gemini/answer/16920332?hl=en)
- The absence of a conversation in an export is not proof that it never existed. With Keep Activity off, ordinary conversations are retained only for up to 72 hours and do not appear in Gemini Apps Activity; Google says Gem chats are not saved in that state. For retained activity, the documented default auto-delete period is 18 months, with user-selectable alternatives. [Manage Gemini Apps activity](https://support.google.com/gemini/answer/13278892?co=GENIE.Platform%3DDesktop&hl=en)
- Google’s cited help does **not** specify a stable internal filename, JSON schema, or guarantee that every item appears as JSON. Treat “I have a JSON file” as an observed artifact, not a promised format. The local-analysis prompt must inventory the extracted archive recursively and report its actual structure before parsing.

## Implications for the two prompts

### 1. Gemini Chat (Web): use a capability gate, then a lead-only extraction

Use a standard **new text chat**, not a Gem or Live chat. Before the long archival prompt, use a short gate that asks Gemini to report whether it can reference past chats for the task and to name any inability. Ask it to include `Previous chats` evidence when shown by the UI. If it reports no access, stop: no wording can obtain inaccessible history.

If the gate succeeds, the archival prompt should say:

- search relevant prior chats, but return only claims Gemini can ground in those chats;
- distinguish a remembered lead from a confirmed decision;
- emit an explicit coverage record naming broad time/topic gaps;
- never claim an exhaustive corpus or fabricate titles/dates;
- state that this output is a **memory-derived lead set**, to be reconciled with Takeout, not the authoritative transcript corpus.

Because Gems are excluded from Memory, the Web prompt cannot be relied upon to recall Gem interactions. Their inclusion belongs to the Takeout workflow.

### 2. Antigravity + Takeout: archive-first, format-agnostic synthesis

The local-analysis prompt should instruct Antigravity to:

- inspect every extracted Takeout part under the raw input directory, including **both** the `Gemini` and `My Activity/Gemini Apps` selections;
- inventory archive folders, filenames, extensions, byte sizes, parse status, and actual schemas before drawing conclusions;
- preserve a source path plus any available event/conversation identifier and timestamp for every derived claim;
- treat Gem definitions/instructions and chat/activity records as distinct evidence types;
- report missing selection(s), unreadable parts, duplicates, and the export cutoff caveat;
- avoid assuming JSONL or a single `conversations.json` file.

This path does not need Gemini’s Memory setting and is the right primary source for benchmark/evaluation history, subject to what was retained in the account and what the export actually contains.

## Recommended immediate check

In Gemini Web, open a fresh **non-Gem text chat** under the intended personal account, verify *Settings & help → Personal Intelligence → Memory* and Keep Activity, then ask a narrow documented-style question such as “Summarize our discussions about CATMAT/CATSER.” If the response presents **Previous chats**, the long Web prompt can proceed as a supplemental lead-generation pass. If not, treat Takeout as the source of record and do not spend further time prompt-tuning around the missing permission.
