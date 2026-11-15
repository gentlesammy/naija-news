"use client";

import { useState, useSyncExternalStore, type ReactNode } from "react";

export type Density = "compact" | "cosy" | "comfortable";
const choices = ["compact", "cosy", "comfortable"] as const;
const subscribe = () => () => undefined;
const clientSnapshot = () => true;
const serverSnapshot = () => false;

/** Children remain server-rendered; density changes presentation, never data.
 * Deliberately session-local: no storage, cookies, history or API requests. */
export function FeedDensity({
  children,
  initialDensity = "cosy",
}: {
  children: ReactNode;
  initialDensity?: Density;
}) {
  const enhanced = useSyncExternalStore(
    subscribe,
    clientSnapshot,
    serverSnapshot,
  );
  const [density, setDensity] = useState<Density>(initialDensity);
  return (
    <div className="density-feed" data-density={density}>
      <div className="density-toolbar">
        {enhanced ? (
          <div
            className="density-options"
            role="group"
            aria-label="Reading density"
          >
            <span>Reading density</span>
            {choices.map((choice) => (
              <button
                key={choice}
                type="button"
                aria-pressed={density === choice}
                onClick={() => setDensity(choice)}
              >
                {choice[0].toUpperCase() + choice.slice(1)}
              </button>
            ))}
          </div>
        ) : (
          <p>Reading density: {density[0].toUpperCase() + density.slice(1)}</p>
        )}
      </div>
      {children}
    </div>
  );
}
