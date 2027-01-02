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
  TextFieldProps,
  ToggleField,
  showModal,
} from "@decky/ui";
import { FC, useCallback, useEffect, useState } from "react";
import {
  AppState,
  AppsResult,
  AppsState,
  CompatTool,
  Preview,
  Progress,
  ShortcutSpec,
  VulkanDriver,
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
  setAppDriver,
  setAppPrerelease,
  setAppSecondScreen,
  setAppShortcut,
  shortcutSpec,
} from "./backend";
import { ProgressRow, RowHeader, isActive, mb } from "./common";
import { showUpdate } from "./notes";
import { ensureShortcut, removeShortcut, setShortcutTool, shortcutExists } from "./steam";

// Steam's text field hands extra props to its <input>, but @decky/ui's type leaves placeholder out
const Input = TextField as FC<TextFieldProps & { placeholder?: string }>;

const note = { fontSize: "12px", opacity: 0.8, marginTop: "8px", wordBreak: "break-all" } as const;
const footerRow = { display: "flex", gap: "8px", justifyContent: "flex-end" };

// the only Lepton with a second screen that can be turned off per app
const LEPTON14_TOOL = "lepton14_dcl";

type Source = "github" | "gitlab" | "gitea";

const SOURCES: { data: Source; label: string }[] = [
  { data: "github", label: "GitHub" },
  { data: "gitlab", label: "GitLab" },
  { data: "gitea", label: "Gitea or Forgejo" },
];

const REPO_FIELD: Record<Source, { label: string; description: string; placeholder: string }> = {
  github: {
    label: "GitHub repository",
    description: "owner/repo, or a link to the repository",
    placeholder: "ImranR98/Obtainium",
  },
  gitlab: {
    label: "GitLab repository",
    description: "owner/repo on gitlab.com, or a link to the repository",
    placeholder: "fdroid/fdroidclient",
  },
  gitea: {
    label: "Repository link",
    description: "The full link, including the site",
    placeholder: "https://codeberg.org/owner/repo",
  },
};

// Stored repos are owner/repo for GitHub, gitlab:host/group/repo for GitLab and host/owner/repo for anything else.
const GITLAB_PREFIX = "gitlab:";

function sourceOf(repo: string): Source {
  if (repo.startsWith(GITLAB_PREFIX)) return "gitlab";
  return repo.split("/").length === 3 ? "gitea" : "github";
}

/** A stored repo without the GitLab marker, as it is shown. */
const repoText = (repo: string) => (repo.startsWith(GITLAB_PREFIX) ? repo.slice(GITLAB_PREFIX.length) : repo);

/** The source a pasted link belongs to, or null when the text isn't a link with a site in it. */
function sourceOfLink(text: string): Source | null {
  const host = text.trim().match(/^(?:https?:\/\/)?([^/\s]+)\/[^/\s]+\/[^/\s]+/i)?.[1].toLowerCase();
  if (!host || !/[.:]/.test(host)) return null;
  if (host === "github.com" || host === "www.github.com") return "github";
  // /-/ is in the address of GitLab's own pages, such as /-/releases
  return /^(www\.)?gitlab\./.test(host) || text.includes("/-/") ? "gitlab" : "gitea";
}

function HelpSection({ label, children }: { label: string; children: string[] }) {
  // focusable so the D-pad can scroll the popup
  return (
    <Field focusable label={label} bottomSeparator="none" childrenLayout="below">
      <div style={{ fontSize: "13px", opacity: 0.85, lineHeight: 1.4 }}>
        {children.map((line) => (
          <div key={line} style={{ marginTop: "4px" }}>
            {line}
          </div>
        ))}
      </div>
    </Field>
  );
}

function AppHelpModal({ closeModal }: { closeModal?: () => void }) {
  return (
    <ModalRoot closeModal={closeModal} onCancel={closeModal}>
      <DialogHeader>Adding an Android app</DialogHeader>
      <DialogBody>
        <HelpSection label="Source">
          {[
            "GitHub: type owner/repo, such as ImranR98/Obtainium, or paste a link to the repository.",
            "GitLab: type owner/repo, such as fdroid/fdroidclient, or paste a link to the repository. A project's own GitLab server needs the full link, with GitLab picked as the source.",
            "Gitea or Forgejo: sites such as Codeberg or a project's own server. Paste the full link, such as https://codeberg.org/owner/repo.",
            "The repository has to be public and publish APKs in its releases.",
          ]}
        </HelpSection>
        <HelpSection label="APK file pattern">
          {[
            "The APK's file name from a release's downloads, with * for the part that changes, such as MyApp-*.apk.",
            "When a release has several APKs, include the part that tells them apart, such as MyApp-*-arm64-v8a.apk.",
            "It has to match exactly one APK. Check pattern shows which file it matches.",
          ]}
        </HelpSection>
        <HelpSection label="Name and folder">
          {[
            "The name is used for the app's folder, its file and its Steam shortcut. Neither can be changed later.",
          ]}
        </HelpSection>
        <HelpSection label="Updates">
          {[
            "The newest release by publish date counts as the latest. Pre-releases are skipped unless you allow them, here or later in the app's settings.",
            "GitLab doesn't mark pre-releases, so there a tag with a word such as alpha, beta or rc counts as one.",
            "GitHub downloads are checked against GitHub's SHA-256. GitLab, Gitea and Forgejo don't publish one, so their downloads are only checked to be a valid APK.",
          ]}
        </HelpSection>
      </DialogBody>
      <DialogFooter>
        <Focusable style={footerRow} flow-children="row">
          <DialogButton onClick={closeModal}>Close</DialogButton>
        </Focusable>
      </DialogFooter>
    </ModalRoot>
  );
}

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
  // GitLab doesn't give a file's size
  return `Matches ${r.asset}${r.size ? ` (${mb(r.size)})` : ""} in ${r.tag}${r.prerelease ? " (pre-release)" : ""}`;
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
    // a text field like the others, with the button in its own row of inline controls
    <TextField
      label="Folder"
      description={description}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      inlineControls={
        <DialogButton
          style={{ width: "auto", minWidth: 0, flex: "0 0 auto", marginLeft: "12px", padding: "8px 16px" }}
          onClick={browse}
        >
          Browse…
        </DialogButton>
      }
    />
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
  const [source, setSource] = useState<Source>(app ? sourceOf(app.repo) : "github");
  const [repo, setRepo] = useState(app ? (sourceOf(app.repo) === "github" ? app.repo : `https://${repoText(app.repo)}`) : "");
  const [pattern, setPattern] = useState(app?.pattern ?? "");
  const [prerelease, setPrerelease] = useState(app?.allow_prerelease ?? false);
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

  const changeRepo = (text: string) => {
    setRepo(text);
    const linked = sourceOfLink(text);
    // an unknown site counts as Gitea, but a self-hosted GitLab looks the same, so a picked GitLab stays
    if (linked && !(linked === "gitea" && source === "gitlab")) setSource(linked);
  };

  // Gitea has no main site, so owner/repo alone would quietly be looked up on GitHub
  const wrongSource = () => {
    if (source !== "gitea" || sourceOfLink(repo)) return false;
    setError(`Paste the full link to the repository, including the site, such as ${REPO_FIELD[source].placeholder}`);
    return true;
  };

  const check = () =>
    run(async () => {
      setError(null);
      if (wrongSource()) return;
      setPreview(await previewApp(repo, pattern, prerelease, source));
    });

  const save = () =>
    run(async () => {
      if (wrongSource()) return;
      const result: AppsResult = app
        ? await editApp(app.id, repo, pattern, source)
        : await addApp(repo, pattern, name, folder, source, prerelease);
      onState(result.state);
      if (result.error) setError(result.error);
      else closeModal?.();
    });

  const trimmedName = name.trim();
  return (
    <ModalRoot closeModal={closeModal} onCancel={closeModal}>
      <DialogHeader>
        {/* the header doesn't stretch its contents, so the row sets its own width to push ? to the right edge */}
        <Focusable style={{ display: "flex", alignItems: "center", gap: "8px", width: "100%", boxSizing: "border-box" }}>
          <div style={{ flex: 1, minWidth: 0 }}>{app ? `Edit ${app.name}` : "Add Android app"}</div>
          <DialogButton
            style={{ width: "auto", minWidth: 0, flex: "0 0 auto", marginLeft: "auto", padding: "4px 14px", fontSize: "16px" }}
            onClick={() => showModal(<AppHelpModal />)}
          >
            ?
          </DialogButton>
        </Focusable>
      </DialogHeader>
      <DialogBody>
        <DropdownItem
          label="Source"
          bottomSeparator="none"
          // the text fields below have no row shading, so this matches them
          highlightOnFocus={false}
          rgOptions={SOURCES}
          selectedOption={source}
          onChange={(option) => setSource(option.data)}
        />
        <Input
          label={REPO_FIELD[source].label}
          description={REPO_FIELD[source].description}
          placeholder={REPO_FIELD[source].placeholder}
          value={repo}
          // otherwise the ? in the header, being first, takes the focus
          focusOnMount
          onChange={(e) => changeRepo(e.target.value)}
        />
        <Input
          label="APK file pattern"
          description="* matches the part that changes, such as the version"
          placeholder="MyApp-*-arm64-v8a.apk"
          value={pattern}
          onChange={(e) => setPattern(e.target.value)}
        />
        {!app && (
          <>
            <ToggleField
              label="Allow pre-releases"
              description="Needed when the repository only publishes pre-releases."
              bottomSeparator="none"
              highlightOnFocus={false}
              checked={prerelease}
              onChange={(value) => {
                setPrerelease(value);
                // the last check was made with the other setting
                setPreview(null);
              }}
            />
            <Input
              label="Name"
              description="Used for the folder, the file and the Steam shortcut. It can't be changed later."
              placeholder="My App"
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
        <Focusable style={footerRow} flow-children="row">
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
        <Focusable style={footerRow} flow-children="row">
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
        <Focusable style={footerRow} flow-children="row">
          <DialogButton onClick={() => choose(false)}>Remove</DialogButton>
          <DialogButton onClick={() => choose(true)}>Delete files</DialogButton>
        </Focusable>
      </DialogFooter>
    </ModalRoot>
  );
}

/** Picks the app's Vulkan driver, which is downloaded the first time. Shown while the app uses Lepton 14. */
function DriverField({
  app,
  drivers,
  onState,
}: {
  app: AppState;
  drivers: VulkanDriver[];
  onState: (s: AppsState) => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [working, setWorking] = useState(false);
  const choose = async (driver: string) => {
    setWorking(true);
    setError(null);
    try {
      const result = await setAppDriver(app.id, driver);
      onState(result.state);
      setError(result.error);
    } catch (e) {
      setError(String(e));
    } finally {
      setWorking(false);
    }
  };
  return (
    <>
      <DropdownItem
        label="Graphics driver (experimental)"
        description={
          working
            ? "Setting up the driver…"
            : "From the app's next start. May be faster or slower depending on the game. In an emulator, pick the system driver. It may have to prepare its shaders again after a change."
        }
        bottomSeparator="none"
        disabled={working}
        rgOptions={[
          { data: "", label: "Default" },
          ...drivers.map((driver) => ({ data: driver.id, label: driver.name })),
        ]}
        selectedOption={app.driver}
        onChange={(option) => choose(option.data)}
      />
      {error && <div style={{ ...note, color: "#ff6b6b" }}>{`⚠ ${error}`}</div>}
    </>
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
  drivers,
  onState,
}: {
  closeModal?: () => void;
  app: AppState;
  defaultDir: string;
  compatTools: CompatTool[];
  drivers: VulkanDriver[];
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
          description={latest ? latest.size ? `${latest.asset} · ${mb(latest.size)}` : latest.asset : undefined}
        >
          {latest ? `${latest.tag}${latest.prerelease ? " (pre-release)" : ""}` : "Unknown"}
        </Field>
        <Field focusable label="Repository" bottomSeparator="none">
          {repoText(app.repo)}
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
            const tool = compatTools.find((t) => t.name === option.data);
            setShortcutTool(app.shortcut, tool?.steam_name ?? option.data);
          }}
        />
        {app.compat_tool === LEPTON14_TOOL && app.second_screen !== null && (
          <ToggleField
            label="Second screen"
            description="Gives the app the bottom screen as a second display, from its next start."
            bottomSeparator="none"
            checked={app.second_screen}
            onChange={async (value) => apply(await setAppSecondScreen(app.id, value))}
          />
        )}
        {app.compat_tool === LEPTON14_TOOL && drivers.length > 0 && (
          <DriverField app={app} drivers={drivers} onState={apply} />
        )}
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
        <Focusable style={footerRow} flow-children="row">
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
  drivers,
  onState,
}: {
  app: AppState;
  progress: Progress | null;
  defaultDir: string;
  compatTools: CompatTool[];
  drivers: VulkanDriver[];
  onState: (s: AppsState) => void;
}) {
  const active = isActive(progress);

  let action = "Reinstall";
  if (app.status === "missing") action = "Install";
  else if (app.update_available) action = "Update ●";

  return (
    <>
      <RowHeader
        label={app.name}
        status={statusText(app)}
        onToggle={() =>
          showModal(
            <AppDetailsModal
              app={app}
              defaultDir={defaultDir}
              compatTools={compatTools}
              drivers={drivers}
              onState={onState}
            />,
          )
        }
        progress={progress}
        active={active}
        onCancel={async () => onState(await cancelApp(app.id))}
        action={action}
        actionDisabled={!app.latest || app.busy}
        onAction={async () => {
          const start = async () => onState(await installApp(app.id));
          if (app.latest && app.status !== "missing" && app.update_available) {
            showUpdate(app.key, app.name, app.latest.tag, start);
          } else await start();
        }}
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
          drivers={state.drivers}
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
