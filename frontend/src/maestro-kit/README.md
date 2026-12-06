# Assistant-ui Default conversation

The conversation uses the assistant-ui [Thread registry item](https://r.assistant-ui.com/thread.json)
and the light tokens used by the [official Styling sample](https://www.assistant-ui.com/docs/guides/styling).
The kit contains the registry source, its dependencies, and the additional registry elements
for the composer popover, run activity and task cards. Basic controls in components/ui come
from the shadcn/ui New York v4 registry. Both upstream MIT licenses are included.

The Maestro adapter supplies the existing message parts, reference IDs and slash commands,
the same queue and interruption callbacks, and the research and decision views. The Thread
layout, composer shell and Markdown styles come from the registry. The question dialog
retains its current form because choices, free text and skipped questions all map to the
existing interrupt responses.

The workspace uses the approved assistant-ui conversation by default. The temporary
legacy recovery path is available through `?maestro-ui=current`. The visual comparison
fixtures have been retired. Maestro's turn activity renders tools and public comments;
private reasoning and the generic registry tool fallback are not part of this presentation.
