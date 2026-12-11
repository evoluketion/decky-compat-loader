import { call } from "@decky/api";

export type ComponentKey = "proton" | "turnip" | "lepton14";

export interface Release {
  tag: string;
  version: string;
  name: string;
  prerelease: boolean;
  published: string | null;
  page: string;
  asset: string;
  size: number;
}

export interface Installed {
  version: string;
  name: string;
  path: string;
}

export interface Progress {
  stage: "downloading" | "verifying" | "installing" | "done" | "cancelled" | "error";
  done: number;
  total: number;
}

// Something outside the plugin the component needs, such as a Steam app.
export interface Prerequisite {
  label: string;
  installed: boolean;
  url: string;
}

export interface ComponentState {
  key: ComponentKey;
  label: string;
  repo: string;
  target: string;
  installed: Installed[];
  current: string | null;
  latest: Release | null;
  update_available: boolean;
  latest_installed: boolean;
  allow_prerelease: boolean;
  error: string | null;
  busy: boolean;
  progress: Progress | null;
  prerequisite: Prerequisite | null;
}

export type State = Record<ComponentKey, ComponentState>;

export const getState = () => call<[], State>("get_state");
export const checkUpdates = () => call<[], State>("check_updates");
export const setAllowPrerelease = (key: ComponentKey, value: boolean) =>
  call<[ComponentKey, boolean], State>("set_allow_prerelease", key, value);
export const install = (key: ComponentKey) => call<[ComponentKey], State>("install", key);
export const removeOldVersions = (key: ComponentKey) =>
  call<[ComponentKey], State>("remove_old_versions", key);
export const cancelInstall = (key: ComponentKey) => call<[ComponentKey], State>("cancel_install", key);

export interface AppRelease extends Release {
  digest: string | null;
}

export interface AppState {
  id: string;
  key: string;
  name: string;
  repo: string;
  pattern: string;
  dir: string;
  path: string;
  // "current" means the file on disk is the one this plugin installed
  status: "missing" | "current" | "unknown";
  current: string | null;
  latest: AppRelease | null;
  update_available: boolean;
  allow_prerelease: boolean;
  compat_tool: string;
  // Steam app id of the app's shortcut, as last recorded; Steam may have dropped it since
  shortcut: number | null;
  error: string | null;
  busy: boolean;
  progress: Progress | null;
}

export interface CompatTool {
  name: string;
  label: string;
  available: boolean;
}

export interface AppsState {
  default_dir: string;
  apps: AppState[];
  compat_tools: CompatTool[];
}

export interface ShortcutSpec {
  name: string;
  exe: string;
  startDir: string;
  launchOptions: string;
  compatTool: string;
  existing: number[];
}

export interface AppsResult {
  error: string | null;
  state: AppsState;
}

export interface Preview {
  error: string | null;
  release: AppRelease | null;
}

export const getAppsState = () => call<[], AppsState>("get_apps_state");
export const previewApp = (repo: string, pattern: string, allowPrerelease = false) =>
  call<[string, string, boolean], Preview>("preview_app", repo, pattern, allowPrerelease);
export const addApp = (repo: string, pattern: string, name: string, folder: string) =>
  call<[string, string, string, string], AppsResult>("add_app", repo, pattern, name, folder);
export const editApp = (id: string, repo: string, pattern: string) =>
  call<[string, string, string], AppsResult>("edit_app", id, repo, pattern);
export const removeApp = (id: string, deleteFiles: boolean) =>
  call<[string, boolean], AppsResult>("remove_app", id, deleteFiles);
export const browseStart = (folder: string) => call<[string], string>("browse_start", folder);
export const setAndroidDir = (folder: string) => call<[string], AppsResult>("set_android_dir", folder);
export const setAppPrerelease = (id: string, value: boolean) =>
  call<[string, boolean], AppsState>("set_app_prerelease", id, value);
export const installApp = (id: string) => call<[string], AppsState>("install_app", id);
export const cancelApp = (id: string) => call<[string], AppsState>("cancel_app", id);
export const shortcutSpec = (id: string) => call<[string], ShortcutSpec | null>("shortcut_spec", id);
export const setAppShortcut = (id: string, appid: number | null) =>
  call<[string, number | null], AppsState>("set_app_shortcut", id, appid);
export const setAppCompatTool = (id: string, tool: string) =>
  call<[string, string], AppsState>("set_app_compat_tool", id, tool);

export interface GithubStatus {
  // epoch seconds; checks are paused until then
  rate_limited_until: number | null;
}

export const getGithubStatus = () => call<[], GithubStatus>("get_github_status");

export interface SelfRelease {
  version: string;
  tag: string;
  url: string;
  size: number;
  hash: string;
}

export interface SelfState {
  enabled: boolean;
  current: string | null;
  latest: SelfRelease | null;
  update_available: boolean;
  error: string | null;
}

export const getSelfState = () => call<[], SelfState>("get_self_state");
export const checkSelfUpdate = () => call<[], SelfState>("check_self_update");

// Decky Loader's own websocket router; its store installs plugins through it too
declare global {
  // eslint-disable-next-line no-var
  var DeckyBackend: { call<A extends unknown[], R>(route: string, ...args: A): Promise<R> };
}

const INSTALL_TYPE_UPDATE = 2;

/**
 * Hands the release zip to Decky, which asks the user to confirm, checks the SHA-256,
 * replaces the plugin folder and reloads it. Settings live outside that folder and are kept.
 * Decky finds the installed copy by its plugin.json name, so `name` must be the manifest's.
 */
export const installSelfUpdate = (name: string, release: SelfRelease) =>
  window.DeckyBackend.call<[string, string, string, string, number], void>(
    "utilities/install_plugin",
    release.url,
    name,
    release.version,
    release.hash,
    INSTALL_TYPE_UPDATE,
  );
