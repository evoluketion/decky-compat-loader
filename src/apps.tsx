import { FileSelectionType, addEventListener, openFilePicker, removeEventListener, toaster } from "@decky/api";
import {
  ButtonItem,
  DialogBody,
  DialogButton,
  DialogFooter,
  DialogHeader,
  DropdownItem,
  Field,
  Focusable,
  ModalRoot,
  PanelSection,
  PanelSectionRow,
  TextField,
  ToggleField,
  showModal,
} from "@decky/ui";
import { useCallback, useEffect, useState } from "react";
import {
  AppState,
  AppsResult,
  AppsState,
  CompatTool,
  Preview,
  Progress,
  ShortcutSpec,
  addApp,
  browseStart,
  cancelApp,
  editApp,
  getAppsState,
  installApp,
  previewApp,
  removeApp,
  setAndroidDir,
  setAppCompatTool,
  setAppPrerelease,
  setAppShortcut,
  shortcutSpec,
} from "./backend";
import { ProgressRow, RowHeader, isActive, mb } from "./common";
import { ensureShortcut, removeShortcut, setShortcutTool, shortcutExists } from "./steam";

const note = { fontSize: "12px", opacity: 0.8, marginTop: "8px", wordBreak: "break-all" } as const;
const footerRow = { display: "flex", gap: "8px", justifyContent: "flex-end" };

/** Adds the app to Steam, or records the shortcut already there; returns null after telling the user why it failed. */
export async function addToSteam(id: string, name: string, spec?: ShortcutSpec | null): Promise<AppsState | null> {
  try {
    spec ??= await shortcutSpec(id);
    if (!spec) return null;
    return await setAppShortcut(id, await ensureShortcut(spec));
  } catch (e) {
    toaster.toast({ title: `Could not add ${name} to Steam`, body: String(e) });
    return null;
  }
}

function previewText(preview: Preview): string {
  if (preview.error || !preview.release) return `⚠ ${preview.error ?? "No matching release"}`;
  const r = preview.release;
  return `Matches ${r.asset} (${mb(r.size)}) in ${r.tag}${r.prerelease ? " (pre-release)" : ""}`;
}

/** A typed path with a Browse button that opens Decky's folder picker. */
function FolderField({
  description,
  value,
  onChange,
}: {
  description?: string;
  value: string;
  onChange: (folder: string) => void;
}) {
  const browse = async () => {
    try {
      const picked = await openFilePicker(FileSelectionType.FOLDER, await browseStart(value), false, true);
      if (picked?.path) onChange(picked.path);
    } catch {
      // closing the picker rejects; the typed value stays
    }
  };
  return (
    <>
      <TextField label="Folder" description={description} value={value} onChange={(e) => onChange(e.target.value)} />
      <Focusable style={{ display: "flex", justifyContent: "flex-end", marginTop: "4px" }}>
        <DialogButton style={{ width: "auto", minWidth: 0, padding: "4px 16px" }} onClick={browse}>
          Browse…
        </DialogButton>
      </Focusable>
    </>
  );
}

/** Adds an app, or with `app` edits its repo and pattern; name and folder stay fixed once added. */
function AppModal({
  closeModal,
  app,
  defaultDir,
  onState,
}: {
  closeModal?: () => void;
  app?: AppState;
  defaultDir: string;
  onState: (s: AppsState) => void;
}) {
  const [repo, setRepo] = useState(app?.repo ?? "");
  const [pattern, setPattern] = useState(app?.pattern ?? "");
  const [name, setName] = useState("");
  const [folder, setFolder] = useState(defaultDir);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [working, setWorking] = useState(false);

  const run = async <T,>(fn: () => Promise<T>) => {
    setWorking(true);
    try {
      return await fn();
    } finally {
      setWorking(false);
    }
  };

  const check = () =>
    run(async () => {
      setError(null);
      setPreview(await previewApp(repo, pattern, app?.allow_prerelease ?? false));
    });

  const save = () =>
    run(async () => {
      const result: AppsResult = app
        ? await editApp(app.id, repo, pattern)
        : await addApp(repo, pattern, name, folder);
      onState(result.state);
      if (result.error) setError(result.error);
      else closeModal?.();
    });

  const trimmedName = name.trim();
  return (
    <ModalRoot closeModal={closeModal} onCancel={closeModal}>
      <DialogHeader>{app ? `Edit ${app.name}` : "Add Android app"}</DialogHeader>
      <DialogBody>
        <TextField
          label="Repository"
          description="owner/repo on GitHub, or a link to a GitHub, Gitea or Forgejo repository"
          value={repo}
          onChange={(e) => setRepo(e.target.value)}
        />
        <TextField
          label="APK file pattern"
          description="* matches anything, for example MyApp-*-arm64-v8a.apk"
          value={pattern}
          onChange={(e) => setPattern(e.target.value)}
        />
        {!app && (
          <>
            <TextField
              label="Name"
              description="Used for the folder, the file and the Steam shortcut. It can't be changed later."
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            <FolderField value={folder} onChange={setFolder} />
            {trimmedName && (
              <div style={note}>{`Saved as ${folder.replace(/\/+$/, "")}/${trimmedName}/${trimmedName}.apk`}</div>
            )}
          </>
        )}
        {preview && <div style={note}>{previewText(preview)}</div>}
        {error && <div style={{ ...note, color: "#ff6b6b" }}>{`⚠ ${error}`}</div>}
      </DialogBody>
      <DialogFooter>
        <Focusable style={footerRow} flow-children="horizontal">
          <DialogButton disabled={working || !repo || !pattern} onClick={check}>
            Check pattern
          </DialogButton>
          <DialogButton disabled={working || !repo || !pattern || (!app && !trimmedName)} onClick={save}>
            {app ? "Save" : "Add"}
          </DialogButton>
        </Focusable>
      </DialogFooter>
    </ModalRoot>
  );
}

function FolderModal({
  closeModal,
  current,
  onState,
}: {
  closeModal?: () => void;
  current: string;
  onState: (s: AppsState) => void;
}) {
  const [folder, setFolder] = useState(current);
  const [error, setError] = useState<string | null>(null);
  return (
    <ModalRoot closeModal={closeModal} onCancel={closeModal}>
      <DialogHeader>Default folder</DialogHeader>
      <DialogBody>
        <FolderField
          description="Apps added from now on go in a folder of their own here. Apps already added stay where they are."
          value={folder}
          onChange={setFolder}
        />
        {error && <div style={{ ...note, color: "#ff6b6b" }}>{`⚠ ${error}`}</div>}
      </DialogBody>
      <DialogFooter>
        <Focusable style={footerRow} flow-children="horizontal">
          <DialogButton
            onClick={async () => {
              const result = await setAndroidDir(folder);
              onState(result.state);
              if (result.error) setError(result.error);
              else closeModal?.();
            }}
          >
            Save
          </DialogButton>
        </Focusable>
      </DialogFooter>
    </ModalRoot>
  );
}

function RemoveModal({
  closeModal,
  app,
  onRemove,
}: {
  closeModal?: () => void;
  app: AppState;
  onRemove: (deleteFiles: boolean) => Promise<void>;
}) {
  const choose = async (deleteFiles: boolean) => {
    closeModal?.();
    await onRemove(deleteFiles);
  };
  return (
    <ModalRoot closeModal={closeModal} onCancel={closeModal} bDestructiveWarning>
      <DialogHeader>{`Remove ${app.name}?`}</DialogHeader>
      <DialogBody>
        <div>{`Stops updating ${app.name} here. "Delete files" also deletes ${app.path} and its Steam shortcut.`}</div>
      </DialogBody>
      <DialogFooter>
        <Focusable style={footerRow} flow-children="horizontal">
          <DialogButton onClick={() => choose(false)}>Remove</DialogButton>
          <DialogButton onClick={() => choose(true)}>Delete files</DialogButton>
        </Focusable>
      </DialogFooter>
    </ModalRoot>
  );
}

function statusText(app: AppState): string {
  if (app.error) return `⚠ ${app.error}`;
  if (app.status === "missing") return "Not downloaded";
  const current = app.current ?? "Unknown version";
  return app.update_available && app.latest ? `${current} → ${app.latest.tag}` : current;
}

/** One app's settings. Keeps itself current while open, since downloads and Steam can change it underneath. */
function AppDetailsModal({
  closeModal,
  app: initial,
  defaultDir,
  compatTools,
  onState,
}: {
  closeModal?: () => void;
  app: AppState;
  defaultDir: string;
  compatTools: CompatTool[];
  onState: (s: AppsState) => void;
}) {
  const [app, setApp] = useState(initial);
  const apply = useCallback(
    (s: AppsState) => {
      onState(s);
      const next = s.apps.find((a) => a.id === initial.id);
      if (next) setApp(next);
    },
    [initial.id, onState],
  );

  useEffect(() => {
    const listener = addEventListener<[string]>("dd_state_changed", (key) => {
      if (key === initial.key) getAppsState().then(apply).catch(() => {});
    });
    return () => removeEventListener("dd_state_changed", listener);
  }, [initial.key, apply]);

  const { latest } = app;
  const inSteam = shortcutExists(app.shortcut);

  return (
    <ModalRoot closeModal={closeModal} onCancel={closeModal}>
      <DialogHeader>{app.name}</DialogHeader>
      <DialogBody>
        <Field focusable label="Installed" bottomSeparator="none">
          {statusText(app)}
        </Field>
        <Field
          focusable
          label="Latest"
          bottomSeparator="none"
          description={latest ? `${latest.asset} · ${mb(latest.size)}` : undefined}
        >
          {latest ? `${latest.tag}${latest.prerelease ? " (pre-release)" : ""}` : "Unknown"}
        </Field>
        <Field focusable label="Repository" bottomSeparator="none">
          {app.repo}
        </Field>
        <Field focusable label="Pattern" bottomSeparator="none">
          {app.pattern}
        </Field>
        <Field focusable label="Saved as" bottomSeparator="none" description={app.path} />
        <ToggleField
          label="Allow pre-releases"
          bottomSeparator="none"
          checked={app.allow_prerelease}
          disabled={app.busy}
          onChange={async (value) => apply(await setAppPrerelease(app.id, value))}
        />
        <DropdownItem
          label="Compatibility tool"
          description="Each Lepton keeps its own app data."
          bottomSeparator="none"
          rgOptions={compatTools.map((t) => ({
            data: t.name,
            label: t.available ? t.label : `${t.label} (not installed)`,
          }))}
          selectedOption={app.compat_tool}
          onChange={async (option) => {
            apply(await setAppCompatTool(app.id, option.data));
            setShortcutTool(app.shortcut, option.data);
          }}
        />
        {inSteam ? (
          <Field focusable label="Steam" bottomSeparator="none">
            In library
          </Field>
        ) : (
          app.status !== "missing" && (
            <ButtonItem
              layout="below"
              bottomSeparator="none"
              onClick={async () => {
                const next = await addToSteam(app.id, app.name);
                if (next) apply(next);
              }}
            >
              Add to Steam
            </ButtonItem>
          )
        )}
      </DialogBody>
      <DialogFooter>
        <Focusable style={footerRow} flow-children="horizontal">
          <DialogButton
            disabled={app.busy}
            onClick={() => showModal(<AppModal app={app} defaultDir={defaultDir} onState={apply} />)}
          >
            Edit
          </DialogButton>
          <DialogButton
            disabled={app.busy}
            onClick={() => {
              closeModal?.();
              showModal(
                <RemoveModal
                  app={app}
                  onRemove={async (deleteFiles) => {
                    if (deleteFiles) removeShortcut(app.shortcut);
                    const result = await removeApp(app.id, deleteFiles);
                    onState(result.state);
                    if (result.error) toaster.toast({ title: `Could not remove ${app.name}`, body: result.error });
                  }}
                />,
              );
            }}
          >
            Remove
          </DialogButton>
          <DialogButton onClick={closeModal}>Close</DialogButton>
        </Focusable>
      </DialogFooter>
    </ModalRoot>
  );
}

function AppRow({
  app,
  progress,
  defaultDir,
  compatTools,
  onState,
}: {
  app: AppState;
  progress: Progress | null;
  defaultDir: string;
  compatTools: CompatTool[];
  onState: (s: AppsState) => void;
}) {
  const active = isActive(app.busy, progress);

  let action = "Reinstall";
  if (app.status === "missing") action = "Install";
  else if (app.update_available) action = "Update ●";

  return (
    <>
      <RowHeader
        label={app.name}
        status={statusText(app)}
        onToggle={() =>
          showModal(<AppDetailsModal app={app} defaultDir={defaultDir} compatTools={compatTools} onState={onState} />)
        }
        progress={progress}
        active={active}
        onCancel={async () => onState(await cancelApp(app.id))}
        action={action}
        actionDisabled={!app.latest || app.busy}
        onAction={async () => onState(await installApp(app.id))}
      />
      {active && <ProgressRow progress={progress!} installing="Checking and saving the APK" />}
    </>
  );
}

export function AppsSection({
  state,
  progress,
  onState,
}: {
  state: AppsState;
  progress: Record<string, Progress>;
  onState: (s: AppsState) => void;
}) {
  return (
    <PanelSection title="Android apps">
      {state.apps.map((app) => (
        <AppRow
          key={app.id}
          app={app}
          progress={progress[app.key] ?? null}
          defaultDir={state.default_dir}
          compatTools={state.compat_tools}
          onState={onState}
        />
      ))}
      <PanelSectionRow>
        <ButtonItem
          layout="below"
          onClick={() => showModal(<AppModal defaultDir={state.default_dir} onState={onState} />)}
        >
          Add app
        </ButtonItem>
      </PanelSectionRow>
      <PanelSectionRow>
        <ButtonItem
          layout="below"
          description={state.default_dir}
          onClick={() => showModal(<FolderModal current={state.default_dir} onState={onState} />)}
        >
          Default folder
        </ButtonItem>
      </PanelSectionRow>
    </PanelSection>
  );
}
