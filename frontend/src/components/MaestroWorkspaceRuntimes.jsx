import React, { Activity, useState } from 'react';
import { AssistantRuntimeProvider } from '@assistant-ui/react';
import { useMaestroAgUiRuntimeAdapter } from '../adapters/MaestroAgUiRuntimeAdapter';

function WorkspaceRuntime({ workspaceId, apiBase, visible, children }) {
  const adapter = useMaestroAgUiRuntimeAdapter({ workspaceId, apiBase });
  return (
    <AssistantRuntimeProvider runtime={adapter.runtime}>
      <Activity mode={visible ? 'visible' : 'hidden'}>
        {children(adapter, workspaceId)}
      </Activity>
    </AssistantRuntimeProvider>
  );
}

// Keep native owners mounted when navigation hides their UI. Retain IDs only;
// messages and stream state stay inside assistant-ui, not in another cache.
export function MaestroWorkspaceRuntimes({ workspaceId, apiBase, children }) {
  const [visited, setVisited] = useState(() => workspaceId == null ? [] : [workspaceId]);
  if (workspaceId != null && !visited.includes(workspaceId)) {
    setVisited([...visited, workspaceId]);
  }
  return visited.map(id => (
    <WorkspaceRuntime key={id} workspaceId={id} apiBase={apiBase} visible={id === workspaceId}>
      {children}
    </WorkspaceRuntime>
  ));
}
