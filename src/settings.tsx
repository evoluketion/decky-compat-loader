import { DialogBody, DialogButton, DialogHeader, Field, Focusable, ModalRoot, ToggleField, showModal, staticClasses } from "@decky/ui";
import { useEffect, useState } from "react";
import manifest from "@decky/manifest";
import { version } from "../package.json";
import { SelfState, getSelfState, setSelfPrerelease } from "./backend";

/** The plugin's own settings. The panel hears of a change through dd_state_changed. */
function SettingsModal({ closeModal }: { closeModal?: () => void }) {
  const [state, setState] = useState<SelfState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    getSelfState().then(setState).catch((e) => setError(String(e)));
  }, []);
  const allow = async (value: boolean) => {
    setSaving(true);
    setError(null);
    try {
      setState(await setSelfPrerelease(value));
    } catch (e) {
      setError(String(e));
    } finally {
      setSaving(false);
    }
  };
  const problem = error ?? state?.error;
  return (
    <ModalRoot closeModal={closeModal} onCancel={closeModal}>
      <DialogHeader>{`${manifest.name} settings`}</DialogHeader>
      <DialogBody>
        <ToggleField
          label="Allow pre-releases"
          description={
            state && !state.enabled
              ? "This build doesn't update itself."
              : "Offers experimental versions of this plugin. Turning it off keeps the installed one until a newer release."
          }
          checked={state?.allow_prerelease ?? false}
          disabled={saving || !state?.enabled}
          onChange={allow}
        />
        <Field label="Version" bottomSeparator="none" description={problem ? `⚠ ${problem}` : undefined}>
          {state?.update_available && state.latest ? `${version} → ${state.latest.version}` : version}
        </Field>
      </DialogBody>
    </ModalRoot>
  );
}

/** The plugin's name at the top of its panel, with a button for its settings beside it. */
export function TitleView() {
  return (
    <Focusable
      className={staticClasses.Title}
      // shares Decky's title bar with its back button, so it must not claim the whole width
      style={{ display: "flex", alignItems: "center", flex: 1, minWidth: 0, gap: "4px", padding: 0, boxShadow: "none" }}
    >
      <div
        style={{
          flex: 1,
          minWidth: 0,
          fontSize: "15px",
          overflow: "hidden",
          textOverflow: "ellipsis",
          whiteSpace: "nowrap",
        }}
      >
        {manifest.name}
      </div>
      <DialogButton
        aria-label="Settings"
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          flexShrink: 0,
          width: "28px",
          minWidth: 0,
          height: "28px",
          padding: 0,
        }}
        onClick={() => showModal(<SettingsModal />)}
      >
        <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none"
          stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <circle cx="12" cy="12" r="3" />
          <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z" />
        </svg>
      </DialogButton>
    </Focusable>
  );
}
