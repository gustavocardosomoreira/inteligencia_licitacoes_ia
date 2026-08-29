/**
 * PNCPQueueEngine — Hybrid Pre-fetcher & Rate Limiter Engine
 * 
 * Prevents PNCP API rate limits / WAF blocks:
 * - Top 3 Candidates: Processed with a 1-second interval (1000ms).
 * - Candidates 4+: Processed with a 4-second interval (4000ms).
 * - On-Demand Click: Bypasses the timer, executing immediate fetch without delay.
 */
export class PNCPQueueEngine {
  constructor(fetchFn, maxRetries = 4) {
    this.fetchFn = fetchFn;
    this.maxRetries = maxRetries;
    this.queue = [];
    this.fetchedSet = new Set();
    this.retryMap = new Map();
    this.inFlight = new Map();
    this.processedCount = 0;
    this.timerId = null;
    this.isProcessing = false;
  }

  enqueueCandidates(candidateIds) {
    if (!Array.isArray(candidateIds)) return;

    for (const id of candidateIds) {
      if (!this.fetchedSet.has(id) && !this.queue.includes(id)) {
        this.queue.push(id);
      }
    }

    if (!this.isProcessing && this.queue.length > 0) {
      this._processNext();
    }
  }

  async fetchOnDemand(candidateId) {
    if (!candidateId) return;

    // Remove from queue if present
    this.queue = this.queue.filter((id) => id !== candidateId);

    try {
      const res = await this._fetchCandidate(candidateId);
      if (res !== false) {
        this.fetchedSet.add(candidateId);
        this.retryMap.delete(candidateId);
      }
    } catch (e) {
      console.error(`Erro ao buscar on-demand para candidato ${candidateId}:`, e);
    }
  }

  _fetchCandidate(candidateId) {
    if (this.inFlight.has(candidateId)) return this.inFlight.get(candidateId);

    const request = Promise.resolve(this.fetchFn(candidateId)).finally(() => {
      this.inFlight.delete(candidateId);
    });
    this.inFlight.set(candidateId, request);
    return request;
  }

  _getRetryDelay(attempts) {
    if (attempts === 1) return 1000;
    if (attempts === 2) return 2000;
    if (attempts === 3) return 4000;
    return 7000;
  }

  async _processNext() {
    if (this.queue.length === 0) {
      this.isProcessing = false;
      if (typeof this.onQueueEmpty === 'function') {
        try {
          this.onQueueEmpty();
        } catch (e) {
          console.error("Erro no callback onQueueEmpty do PNCPQueueEngine:", e);
        }
      }
      return;
    }

    this.isProcessing = true;
    const nextId = this.queue.shift();

    let success = false;
    try {
      const res = await this._fetchCandidate(nextId);
      success = res !== false;
    } catch (e) {
      console.error(`Erro ao pré-buscar candidato ${nextId}:`, e);
      success = false;
    }

    let delay = 1000;
    if (success) {
      this.fetchedSet.add(nextId);
      this.retryMap.delete(nextId);
      this.processedCount++;

      // 3-Tier PNCP Rate Limiting Architecture:
      // - Tier 1 (processedCount < 3): 1s (1000ms) interval for top 3 candidates
      // - Tier 2 (processedCount >= 3 && processedCount < 15): 4s (4000ms) interval for candidates 4 to 15
      // - Tier 3 (processedCount >= 15): 7s (7000ms) interval for long-tail candidates until the very last entry in the workspace
      if (this.processedCount >= 15) {
        delay = 7000;
      } else if (this.processedCount >= 3) {
        delay = 4000;
      }
    } else {
      const attempts = (this.retryMap.get(nextId) || 0) + 1;
      this.retryMap.set(nextId, attempts);

      if (attempts <= this.maxRetries) {
        // Re-insert at front of queue so top-ranked candidates are retried immediately before proceeding
        this.queue.unshift(nextId);
        // Exponential backoff retry delay: 1s -> 2s -> 4s -> 7s
        delay = this._getRetryDelay(attempts);
      } else {
        // Max retries exceeded: mark fetched to prevent infinite loops on broken IDs
        this.fetchedSet.add(nextId);
        this.processedCount++;
        delay = this.processedCount >= 15 ? 7000 : (this.processedCount >= 3 ? 4000 : 1000);
      }
    }

    this.timerId = setTimeout(() => {
      this._processNext();
    }, delay);
  }

  reset() {
    if (this.timerId) clearTimeout(this.timerId);
    this.queue = [];
    this.fetchedSet.clear();
    this.retryMap.clear();
    this.inFlight.clear();
    this.processedCount = 0;
    this.isProcessing = false;
  }
}
