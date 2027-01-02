import type { Progress } from "./backend";

const FINISHED: Progress["stage"][] = ["done", "cancelled", "error"];

/**
 * Collects the installs Steam has to restart for, and calls `prompt` once with all of them when nothing is
 * downloading or installing any more. Restarting earlier would also cut off the downloads still running.
 */
export function restartQueue<K extends string>(
  needsRestart: (key: string) => key is K,
  otherDownload: () => boolean,
  prompt: (keys: K[]) => void,
) {
  const running = new Set<string>();
  let installed: K[] = [];

  const flush = () => {
    if (running.size > 0 || otherDownload() || installed.length === 0) return;
    const keys = installed;
    installed = [];
    prompt(keys);
  };

  return {
    flush,
    progress(key: string, stage: Progress["stage"]) {
      if (!FINISHED.includes(stage)) {
        running.add(key);
        return;
      }
      running.delete(key);
      if (stage === "done" && needsRestart(key) && !installed.includes(key)) installed.push(key);
      flush();
    },
  };
}
