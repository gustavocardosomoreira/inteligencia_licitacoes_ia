/**
 * useSSEStream - Reusable hook for SSE (Server-Sent Events) streaming.
 *
 * Provides connection management, automatic retry, event dispatching,
 * and cleanup for SSE endpoints. Designed to be used with both the
 * deep analysis stream and the chat streaming endpoints.
 *
 * Usage:
 *   const { connect, disconnect, isRunning, lastEvent } = useSSEStream({
 *     onMessage: (data) => { ... },
 *     onThought: (data) => { ... },
 *     onToolCall: (data) => { ... },
 *     onPipelineStep: (data) => { ... },
 *     onError: (data) => { ... },
 *     onComplete: () => { ... },
 *   });
 *
 *   connect('/api/workspace/123/chat/stream', { method: 'POST', body: ... });
 */

import { useState, useRef, useCallback, useEffect } from 'react';

const DEFAULT_RETRY_DELAY = 1000;
const MAX_RETRIES = 3;

/**
 * Parse an SSE text chunk from a ReadableStream into individual events.
 */
function parseSSEChunk(chunk) {
  const events = [];
  const lines = chunk.split('\n');
  let eventType = 'message';
  let eventData = '';

  for (const line of lines) {
    if (line.startsWith('event:')) {
      eventType = line.slice(6).trim();
    } else if (line.startsWith('data:')) {
      eventData += line.slice(5).trim();
    } else if (line === '' && eventData) {
      events.push({ type: eventType, data: eventData });
      eventType = 'message';
      eventData = '';
    }
  }

  if (eventData) {
    events.push({ type: eventType, data: eventData });
  }

  return events;
}

/**
 * Hook for managing SSE connections with retry and cleanup.
 */
export function useSSEStream(options = {}) {
  const {
    onMessage,
    onThought,
    onToolCall,
    onToolResult,
    onPipelineStep,
    onCheckpoint,
    onArtifact,
    onError,
    onComplete,
    onConnectionChange,
    retryDelay = DEFAULT_RETRY_DELAY,
    maxRetries = MAX_RETRIES,
    autoRetry = false,
  } = options;

  const [isRunning, setIsRunning] = useState(false);
  const [lastEvent, setLastEvent] = useState(null);
  const [retryCount, setRetryCount] = useState(0);
  const [error, setError] = useState(null);

  const eventSourceRef = useRef(null);
  const abortControllerRef = useRef(null);
  const retryTimeoutRef = useRef(null);
  const optionsRef = useRef(options);

  useEffect(() => {
    optionsRef.current = options;
  }, [options]);

  const disconnect = useCallback(() => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    if (retryTimeoutRef.current) {
      clearTimeout(retryTimeoutRef.current);
      retryTimeoutRef.current = null;
    }
    setIsRunning(false);
    onConnectionChange?.(false);
  }, [onConnectionChange]);

  const dispatchEvent = useCallback((eventType, rawData) => {
    let parsed;
    try {
      parsed = typeof rawData === 'string' ? JSON.parse(rawData) : rawData;
    } catch {
      parsed = rawData;
    }

    setLastEvent({ type: eventType, data: parsed, timestamp: Date.now() });

    const opts = optionsRef.current;
    switch (eventType) {
      case 'message':    opts.onMessage?.(parsed); break;
      case 'thought':    opts.onThought?.(parsed); break;
      case 'tool_call':  opts.onToolCall?.(parsed); break;
      case 'tool_result':opts.onToolResult?.(parsed); break;
      case 'pipeline_step': opts.onPipelineStep?.(parsed); break;
      case 'checkpoint': opts.onCheckpoint?.(parsed); break;
      case 'artifact':   opts.onArtifact?.(parsed); break;
      case 'error':      opts.onError?.(parsed); break;
      default:           console.debug('Unknown SSE event:', eventType, parsed);
    }
  }, []);

  const handleRetry = useCallback((url, fetchOpts) => {
    if (!autoRetry) return;
    setRetryCount((prev) => {
      if (prev >= maxRetries) {
        setError(`Max retries (${maxRetries}) exceeded`);
        return prev;
      }
      const next = prev + 1;
      retryTimeoutRef.current = setTimeout(() => {
        connect(url, fetchOpts);
      }, retryDelay * next);
      return next;
    });
  }, [autoRetry, maxRetries, retryDelay]);

  const connect = useCallback((url, fetchOptions = {}) => {
    disconnect();
    setIsRunning(true);
    setError(null);
    onConnectionChange?.(true);

    // POST with body: use fetch + ReadableStream for SSE
    if (fetchOptions.method === 'POST' && fetchOptions.body) {
      const controller = new AbortController();
      abortControllerRef.current = controller;

      (async () => {
        try {
          const response = await fetch(url, {
            ...fetchOptions,
            signal: controller.signal,
            headers: {
              'Accept': 'text/event-stream',
              ...(fetchOptions.headers || {}),
            },
          });

          if (!response.ok) {
            throw new Error(`HTTP ${response.status}: ${response.statusText}`);
          }

          const reader = response.body.getReader();
          const decoder = new TextDecoder();
          let buffer = '';

          while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const events = parseSSEChunk(buffer);
            // Keep any incomplete trailing fragment in the buffer
            const lastNewline = buffer.lastIndexOf('\n');
            buffer = lastNewline >= 0 ? buffer.slice(lastNewline + 1) : '';

            for (const evt of events) {
              dispatchEvent(evt.type, evt.data);
            }
          }

          optionsRef.current.onComplete?.();
        } catch (err) {
          if (err.name === 'AbortError') return;
          console.error('SSE stream error:', err);
          setError(err.message);
          optionsRef.current.onError?.({ mensagem: err.message });
          handleRetry(url, fetchOptions);
        } finally {
          setIsRunning(false);
          onConnectionChange?.(false);
        }
      })();
    } else {
      // GET request: use native EventSource
      const es = new EventSource(url);
      eventSourceRef.current = es;

      const eventTypes = [
        'message', 'thought', 'tool_call', 'tool_result',
        'pipeline_step', 'checkpoint', 'artifact', 'error'
      ];

      for (const type of eventTypes) {
        es.addEventListener(type, (event) => {
          dispatchEvent(type, event.data);
        });
      }

      es.onopen = () => {
        setRetryCount(0);
        setError(null);
      };

      es.onerror = () => {
        if (es.readyState === EventSource.CLOSED) {
          disconnect();
          handleRetry(url, fetchOptions);
        }
      };
    }
  }, [disconnect, onConnectionChange, dispatchEvent, handleRetry]);

  useEffect(() => {
    return () => disconnect();
  }, [disconnect]);

  return {
    connect,
    disconnect,
    isRunning,
    lastEvent,
    retryCount,
    error,
  };
}

export default useSSEStream;
