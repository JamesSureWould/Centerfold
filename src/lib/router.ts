export type PrimarySection =
  | 'feed'
  | 'people'
  | 'tags'
  | 'discover'
  | 'downloads'
  | 'unsorted'
  | 'settings';

export type SettingsSubTab =
  | 'preferences'
  | 'providers'
  | 'integrations'
  | 'download_profiles'
  | 'scanner'
  | 'classifier'
  | 'sources_yaml'
  | 'cookies'
  | 'architecture';

export type DownloadsSubTab = 'queue' | 'scheduler' | 'profiles';

export interface AppRoute {
  section: PrimarySection;
  personId: number | null;
  settingsTab: SettingsSubTab;
  downloadsTab: DownloadsSubTab;
  feedTag: string;
}

const VALID_SETTINGS_TABS: ReadonlySet<SettingsSubTab> = new Set([
  'preferences',
  'providers',
  'integrations',
  'download_profiles',
  'scanner',
  'classifier',
  'sources_yaml',
  'cookies',
  'architecture',
]);

const SETTINGS_TAB_ALIASES: Record<string, SettingsSubTab> = {
  library: 'preferences',
  'download-profiles': 'download_profiles',
  'sources-yaml': 'sources_yaml',
};

const VALID_DOWNLOADS_TABS: ReadonlySet<DownloadsSubTab> = new Set([
  'queue',
  'scheduler',
  'profiles',
]);

export function parseLocation(
  pathname: string = window.location.pathname,
  search: string = window.location.search,
): AppRoute {
  const cleanPath = pathname.replace(/\/+$/, '') || '/';
  const segments = cleanPath.split('/').filter(Boolean);
  const params = new URLSearchParams(search);
  const feedTag = (params.get('tag') || '').trim();

  const base: AppRoute = {
    section: 'feed',
    personId: null,
    settingsTab: 'preferences',
    downloadsTab: 'queue',
    feedTag: '',
  };

  if (segments.length === 0 || segments[0] === 'feed') {
    return { ...base, section: 'feed', feedTag };
  }

  const head = segments[0].toLowerCase();

  if (head === 'people') {
    if (segments[1] && /^\d+$/.test(segments[1])) {
      const parsedId = Number.parseInt(segments[1], 10);
      if (Number.isSafeInteger(parsedId) && parsedId > 0) {
        return { ...base, section: 'people', personId: parsedId };
      }
    }
    return { ...base, section: 'people', personId: null };
  }

  if (head === 'tags') {
    return { ...base, section: 'tags' };
  }

  if (head === 'discover') {
    return { ...base, section: 'discover' };
  }

  if (head === 'downloads') {
    const rawSub = (segments[1] || 'queue').toLowerCase() as DownloadsSubTab;
    const downloadsTab = VALID_DOWNLOADS_TABS.has(rawSub) ? rawSub : 'queue';
    return { ...base, section: 'downloads', downloadsTab };
  }

  if (head === 'unsorted') {
    return { ...base, section: 'unsorted' };
  }

  if (head === 'settings') {
    const rawSub = (segments[1] || 'preferences').toLowerCase();
    const mapped = SETTINGS_TAB_ALIASES[rawSub] ?? (rawSub as SettingsSubTab);
    const settingsTab = VALID_SETTINGS_TABS.has(mapped) ? mapped : 'preferences';
    return { ...base, section: 'settings', settingsTab };
  }

  return base;
}

export function buildRouteHref(route: {
  section: PrimarySection;
  personId?: number | null;
  settingsTab?: SettingsSubTab;
  downloadsTab?: DownloadsSubTab;
  feedTag?: string;
}): string {
  switch (route.section) {
    case 'feed': {
      const trimmedTag = route.feedTag?.trim();
      return trimmedTag ? `/?tag=${encodeURIComponent(trimmedTag)}` : '/';
    }
    case 'people':
      return route.personId ? `/people/${route.personId}` : '/people';
    case 'tags':
      return '/tags';
    case 'discover':
      return '/discover';
    case 'downloads':
      return route.downloadsTab && route.downloadsTab !== 'queue'
        ? `/downloads/${route.downloadsTab}`
        : '/downloads';
    case 'unsorted':
      return '/unsorted';
    case 'settings':
      return `/settings/${route.settingsTab || 'preferences'}`;
    default:
      return '/';
  }
}

export function personHref(personId: number): string {
  return `/people/${personId}`;
}

export function sectionHref(section: PrimarySection): string {
  return buildRouteHref({ section });
}

export function settingsTabHref(tab: SettingsSubTab): string {
  return buildRouteHref({ section: 'settings', settingsTab: tab });
}

export function downloadsTabHref(tab: DownloadsSubTab): string {
  return buildRouteHref({ section: 'downloads', downloadsTab: tab });
}

export function isModifiedClick(event: {
  button: number;
  metaKey: boolean;
  ctrlKey: boolean;
  shiftKey: boolean;
  altKey: boolean;
}): boolean {
  return event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey;
}

export function pushRouteUrl(href: string, replace = false): void {
  if (typeof window === 'undefined') return;
  const current = `${window.location.pathname}${window.location.search}`;
  if (current === href) return;
  if (replace) {
    window.history.replaceState(null, '', href);
  } else {
    window.history.pushState(null, '', href);
  }
}
