/**
 * Pub/Sub-shaped event bus.
 *
 * The interface mirrors what a GCP Pub/Sub publisher/subscriber pair does:
 * publish a typed event to a topic, deliver it to every subscriber, retry a
 * failing handler with backoff, and park the event in a dead-letter queue
 * after the retries are exhausted. The implementation is in-memory so the
 * service runs and tests anywhere without a GCP project; swapping the
 * transport for @google-cloud/pubsub keeps the same method signatures, and
 * no live Pub/Sub topic is claimed.
 */
export interface DomainEvent<T = unknown> {
  id: string;
  topic: string;
  type: string;
  payload: T;
  publishedAt: string;
  attempt: number;
}

export type EventHandler<T = unknown> = (event: DomainEvent<T>) => Promise<void> | void;

export interface DeadLetterEntry {
  event: DomainEvent;
  error: string;
  failedAt: string;
}

const MAX_ATTEMPTS = 3;
const BACKOFF_MS = [100, 200, 400];

export class EventBus {
  private handlers = new Map<string, Array<EventHandler>>();
  private deadLetter: DeadLetterEntry[] = [];
  private counter = 0;

  subscribe<T>(topic: string, handler: EventHandler<T>): void {
    const list = this.handlers.get(topic) ?? [];
    list.push(handler as EventHandler);
    this.handlers.set(topic, list);
  }

  subscriberCount(topic: string): number {
    return this.handlers.get(topic)?.length ?? 0;
  }

  async publish<T>(topic: string, type: string, payload: T): Promise<DomainEvent<T>> {
    const event: DomainEvent<T> = {
      id: `evt-${Date.now().toString(36)}-${(this.counter += 1)}`,
      topic,
      type,
      payload,
      publishedAt: new Date().toISOString(),
      attempt: 0,
    };
    const handlers = this.handlers.get(topic) ?? [];
    for (const handler of handlers) {
      await this.deliverWithRetry(event, handler);
    }
    return event;
  }

  private async deliverWithRetry(event: DomainEvent, handler: EventHandler): Promise<void> {
    for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt += 1) {
      try {
        event.attempt = attempt;
        await handler(event);
        return;
      } catch (error) {
        if (attempt === MAX_ATTEMPTS) {
          this.deadLetter.push({
            event: { ...event },
            error: error instanceof Error ? error.message : String(error),
            failedAt: new Date().toISOString(),
          });
          return;
        }
        await new Promise((resolve) => setTimeout(resolve, BACKOFF_MS[attempt - 1]));
      }
    }
  }

  deadLetters(): DeadLetterEntry[] {
    return [...this.deadLetter];
  }

  clearDeadLetters(): void {
    this.deadLetter = [];
  }
}
