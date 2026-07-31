/**
 * PNCPQueueEngine — Hybrid Pre-fetcher & Rate Limiter Engine
 * 
 * Prevents PNCP API rate limits / WAF blocks:
 * - Top 3 Candidates: Processed with a 1-second interval (1000ms).
 * - Candidates 4+: Processed with a 4-second interval (4000ms).
 * - On-Demand Click: Bypasses the timer, executing immediate fetch without delay.
 */
export class PNCPQueueEngine {
  constructor(fetchFn) {
    this.fetchFn = fetchFn;
    this.queue = [];
    this.fetchedSet = new Set();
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
    this.fetchedSet.add(candidateId);

    try {
      await this.fetchFn(candidateId);
    } catch (e) {
      console.error(`Erro ao buscar no-demand para candidato ${candidateId}:`, e);
    }
  }

  async _processNext() {
    if (this.queue.length === 0) {
      this.isProcessing = false;
      return;
    }

    this.isProcessing = true;
    const nextId = this.queue.shift();
    this.fetchedSet.add(nextId);

    try {
      await this.fetchFn(nextId);
    } catch (e) {
      console.error(`Erro ao pré-buscar candidato ${nextId}:`, e);
    }

    this.processedCount++;
    // Polite PNCP rate limit timers: 1s (1000ms) for top 3 candidates, 4s (4000ms) for candidates 4+
    const delay = this.processedCount < 3 ? 1000 : 4000;

    this.timerId = setTimeout(() => {
      this._processNext();
    }, delay);
  }

  reset() {
    if (this.timerId) clearTimeout(this.timerId);
    this.queue = [];
    this.fetchedSet.clear();
    this.processedCount = 0;
    this.isProcessing = false;
  }
}
