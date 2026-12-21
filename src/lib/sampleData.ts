import type {
  ClassifierTestRequest,
  ClassifierTestResponse,
  DiscoverBoard,
  DiscoverCard,
  DiscoverProfilePreview,
  DownloadSchedule,
  DownloadSourceProfile,
  HealthResponse,
  HubTag,
  IntegrationsConfigResponse,
  JobRecord,
  MediaItem,
  MediaKind,
  Person,
  ProvidersConfigResponse,
  SourceRule,
  StashPersonScenesResponse,
  SystemLayoutResponse,
  WhisparrPerformerStatusResponse,
} from '../types/centerfold';

export const PORTRAIT_ASSETS = [
  '/src/assets/images/editorial_portrait_one_1797784836577.jpg',
  '/src/assets/images/editorial_portrait_two_1797784838504.jpg',
  '/src/assets/images/editorial_portrait_three_1797784839810.jpg',
  '/src/assets/images/editorial_portrait_four_1797784841048.jpg',
];

export const DEFAULT_SOURCE_RULES: SourceRule[] = [
  {
    slug: 'playboy',
    name: 'Playboy',
    category: 'publication',
    priority: 100,
    domains: ['playboy.com', 'playboyplus.com'],
    keywords: ['playboy', 'playmate', 'centerfold', 'cyber girl'],
    patterns: ['\\bplayboy(?:\\s+plus|\\s+magazine)?\\b', '\\bpb[-_\\s]?(?:shoot|issue|set)\\b'],
  },
  {
    slug: 'vogue',
    name: 'Vogue',
    category: 'publication',
    priority: 95,
    domains: ['vogue.com', 'vogue.co.uk', 'vogue.fr', 'vogue.it'],
    keywords: ['vogue', 'vogue italia', 'vogue paris', 'british vogue'],
    patterns: ['\\bvogue(?:\\s+(?:italia|paris|uk|us|japan|espana))?\\b'],
  },
  {
    slug: 'sports-illustrated',
    name: 'Sports Illustrated',
    category: 'publication',
    priority: 95,
    domains: ['swimsuit.si.com', 'si.com'],
    keywords: ['sports illustrated', 'si swimsuit'],
    patterns: ['\\b(?:sports\\s+illustrated|si\\s+swimsuit)\\b'],
  },
  {
    slug: 'maxim',
    name: 'Maxim',
    category: 'publication',
    priority: 90,
    domains: ['maxim.com'],
    keywords: ['maxim', 'maxim hot 100'],
    patterns: ['\\bmaxim(?:\\s+(?:magazine|shoot|issue))?\\b'],
  },
  {
    slug: 'esquire',
    name: 'Esquire',
    category: 'publication',
    priority: 90,
    domains: ['esquire.com'],
    keywords: ['esquire'],
    patterns: ['\\besquire(?:\\s+(?:magazine|shoot|uk|us))?\\b'],
  },
  {
    slug: 'harpers-bazaar',
    name: 'Harpers Bazaar',
    category: 'publication',
    priority: 90,
    domains: ['harpersbazaar.com'],
    keywords: ["harper's bazaar", 'harpers bazaar'],
    patterns: ["\\bharper'?s\\s+bazaar\\b"],
  },
  {
    slug: 'gq',
    name: 'GQ',
    category: 'publication',
    priority: 85,
    domains: ['gq.com', 'gq-magazine.co.uk'],
    keywords: ['gq magazine', 'gq shoot'],
    patterns: ['\\bgq(?:\\s+(?:magazine|uk|us|italia|shoot|cover))?\\b'],
  },
  {
    slug: 'elle',
    name: 'Elle',
    category: 'publication',
    priority: 85,
    domains: ['elle.com'],
    keywords: ['elle magazine', 'elle shoot'],
    patterns: ['\\belle\\s+(?:magazine|editorial|cover|shoot|uk|us|france)\\b'],
  },
  {
    slug: 'patreon',
    name: 'Patreon',
    category: 'creator',
    priority: 70,
    domains: ['patreon.com'],
    keywords: ['patreon'],
    patterns: ['\\bpatreon\\b'],
  },
  {
    slug: 'instagram',
    name: 'Instagram',
    category: 'social',
    priority: 65,
    domains: ['instagram.com', 'instagr.am', 'cdninstagram.com'],
    keywords: ['instagram', 'ig story', 'ig reel', 'instastory'],
    patterns: ['\\b(?:instagram|instastory|ig[-_\\s](?:story|reel|post|live))\\b'],
  },
  {
    slug: 'twitter-x',
    name: 'Twitter X',
    category: 'social',
    priority: 62,
    domains: ['x.com', 'twitter.com', 'twimg.com', 'vxtwitter.com', 'fxtwitter.com'],
    keywords: ['twitter', 'tweet', 'x.com'],
    patterns: ['\\b(?:twitter|tweet|x\\.com/[a-z0-9_]+/status)\\b'],
  },
  {
    slug: 'reddit',
    name: 'Reddit',
    category: 'social',
    priority: 58,
    domains: ['reddit.com', 'old.reddit.com', 'redd.it', 'i.redd.it', 'v.redd.it'],
    keywords: ['reddit', 'subreddit', 'r/gentlemanboners', 'r/celebs', 'r/oldschoolcool'],
    patterns: ['\\br/[a-z0-9_]{2,32}\\b', '\\b(?:reddit|redd\\.it)\\b'],
  },
  {
    slug: 'red-carpet',
    name: 'Red Carpet',
    category: 'event',
    priority: 50,
    domains: ['gettyimages.com'],
    keywords: ['red carpet', 'met gala', 'cannes film festival', 'academy awards', 'premiere'],
    patterns: ['\\b(?:red\\s+carpet|met\\s+gala|cannes|premiere|photocall)\\b'],
  },
];

export const INITIAL_PREVIEW_PEOPLE: Person[] = [
  {
    id: 1,
    slug: 'claire-delacroix',
    display_name: 'Claire Delacroix',
    sort_name: 'Delacroix, Claire',
    bio: 'Classic monochrome studio and cinema monograph archive. Linked across TMDB and editorial print indices.',
    birthdate: '1989-04-18',
    country: 'France',
    avatar_media_id: 101,
    cover_media_id: 101,
    avatar_thumb_url: PORTRAIT_ASSETS[0],
    is_favorite: true,
    is_followed: true,
    aliases: [
      { id: 101, alias: 'Claire D.', is_primary: false, created_at: '2026-12-01T10:00:00Z' },
      { id: 102, alias: 'C. Delacroix', is_primary: false, created_at: '2026-12-01T10:00:00Z' },
    ],
    external_ids: [
      {
        id: 201,
        provider: 'tmdb_id',
        external_id: '149281',
        url: 'https://www.themoviedb.org/person/149281',
        metadata: {},
        created_at: '2026-12-01T10:00:00Z',
        updated_at: '2026-12-01T10:00:00Z',
      },
      {
        id: 202,
        provider: 'instagram',
        external_id: '@clairedelacroix',
        url: 'https://instagram.com/clairedelacroix',
        metadata: {},
        created_at: '2026-12-01T10:00:00Z',
        updated_at: '2026-12-01T10:00:00Z',
      },
    ],
    media_counts: { total: 2, photos: 2, clips: 0 },
    created_at: '2026-12-01T10:00:00Z',
    updated_at: '2026-12-18T14:20:00Z',
    preview_portrait_url: PORTRAIT_ASSETS[0],
  },
  {
    id: 2,
    slug: 'elena-marchetti',
    display_name: 'Elena Marchetti',
    sort_name: 'Marchetti, Elena',
    bio: 'Milan and Paris runway editorial series archived across Vogue Italia, Harpers Bazaar, and Red Carpet shoots.',
    birthdate: '1993-09-07',
    country: 'Italy',
    avatar_media_id: 103,
    cover_media_id: 103,
    avatar_thumb_url: PORTRAIT_ASSETS[1],
    is_favorite: true,
    is_followed: true,
    aliases: [{ id: 103, alias: 'Elena M.', is_primary: false, created_at: '2026-12-02T10:00:00Z' }],
    external_ids: [
      {
        id: 203,
        provider: 'babepedia_slug',
        external_id: 'Elena_Marchetti',
        url: null,
        metadata: {},
        created_at: '2026-12-02T10:00:00Z',
        updated_at: '2026-12-02T10:00:00Z',
      },
      {
        id: 204,
        provider: 'stashdb_id',
        external_id: '8c4e1f22-91b4-4a93-9c1a-730f92b41102',
        url: null,
        metadata: {},
        created_at: '2026-12-02T10:00:00Z',
        updated_at: '2026-12-02T10:00:00Z',
      },
    ],
    media_counts: { total: 2, photos: 2, clips: 0 },
    created_at: '2026-12-02T10:00:00Z',
    updated_at: '2026-12-19T09:15:00Z',
    preview_portrait_url: PORTRAIT_ASSETS[1],
  },
  {
    id: 3,
    slug: 'freja-lindqvist',
    display_name: 'Freja Lindqvist',
    sort_name: 'Lindqvist, Freja',
    bio: 'High-contrast sculptural fashion and print portraiture indexed by publication source and shoot year.',
    birthdate: '1995-01-24',
    country: 'Sweden',
    avatar_media_id: 105,
    cover_media_id: 105,
    avatar_thumb_url: PORTRAIT_ASSETS[2],
    is_favorite: false,
    is_followed: false,
    aliases: [{ id: 104, alias: 'Freja L.', is_primary: false, created_at: '2026-12-03T10:00:00Z' }],
    external_ids: [
      {
        id: 205,
        provider: 'whisparr_id',
        external_id: 'whp-40812',
        url: null,
        metadata: {},
        created_at: '2026-12-03T10:00:00Z',
        updated_at: '2026-12-03T10:00:00Z',
      },
    ],
    media_counts: { total: 1, photos: 1, clips: 0 },
    created_at: '2026-12-03T10:00:00Z',
    updated_at: '2026-12-15T18:45:00Z',
    preview_portrait_url: PORTRAIT_ASSETS[2],
  },
  {
    id: 4,
    slug: 'haruka-sato',
    display_name: 'Haruka Sato',
    sort_name: 'Sato, Haruka',
    bio: 'Tokyo architectural lookbooks, magazine spreads, and studio motion clips structured under strict subject paths.',
    birthdate: '1997-11-12',
    country: 'Japan',
    avatar_media_id: 106,
    cover_media_id: 106,
    avatar_thumb_url: PORTRAIT_ASSETS[3],
    is_favorite: false,
    is_followed: true,
    aliases: [{ id: 105, alias: 'Sato Haruka', is_primary: false, created_at: '2026-12-04T10:00:00Z' }],
    external_ids: [
      {
        id: 206,
        provider: 'tmdb_id',
        external_id: '2847192',
        url: 'https://www.themoviedb.org/person/2847192',
        metadata: {},
        created_at: '2026-12-04T10:00:00Z',
        updated_at: '2026-12-04T10:00:00Z',
      },
      {
        id: 207,
        provider: 'stash_id',
        external_id: '42',
        url: null,
        metadata: {},
        created_at: '2026-12-04T10:00:00Z',
        updated_at: '2026-12-04T10:00:00Z',
      },
    ],
    media_counts: { total: 1, photos: 1, clips: 0 },
    created_at: '2026-12-04T10:00:00Z',
    updated_at: '2026-12-17T11:10:00Z',
    preview_portrait_url: PORTRAIT_ASSETS[3],
  },
];

export const INITIAL_PREVIEW_MEDIA: MediaItem[] = [
  {
    id: 101,
    library_section: 'people',
    person_id: 1,
    person_name: 'Claire Delacroix',
    artist_name: null,
    source_id: 1,
    source_name: 'Vogue',
    media_type: 'image',
    relative_path: 'People/Claire Delacroix/Vogue/Vogue Paris Studio 001.jpg',
    filename: 'Vogue Paris Studio 001.jpg',
    sha256: 'a4b1f8c29e7d34210c92817f6e5d4c3b2a109876543210fedcba987654321001',
    file_size: 2_480_112,
    mime_type: 'image/jpeg',
    width: 1200,
    height: 1600,
    duration_sec: null,
    fps: null,
    source_url: 'https://www.vogue.fr/mode/article/claire-delacroix-monograph',
    tags: ['monochrome', 'studio', '35mm'],
    thumb_url: PORTRAIT_ASSETS[0],
    preview_url: null,
    stream_url: PORTRAIT_ASSETS[0],
    is_favorite: true,
    created_at: '2026-12-18T14:20:00Z',
    updated_at: '2026-12-18T14:20:00Z',
  },
  {
    id: 102,
    library_section: 'people',
    person_id: 1,
    person_name: 'Claire Delacroix',
    artist_name: null,
    source_id: 2,
    source_name: '_General',
    media_type: 'image',
    relative_path: 'People/Claire Delacroix/_General/Photos/contact_sheet_014.jpg',
    filename: 'contact_sheet_014.jpg',
    sha256: 'b5c2f8c29e7d34210c92817f6e5d4c3b2a109876543210fedcba987654321002',
    file_size: 1_912_400,
    mime_type: 'image/jpeg',
    width: 1080,
    height: 1440,
    duration_sec: null,
    fps: null,
    source_url: null,
    tags: ['monochrome', 'candid'],
    thumb_url: PORTRAIT_ASSETS[0],
    preview_url: null,
    stream_url: PORTRAIT_ASSETS[0],
    is_favorite: false,
    created_at: '2026-12-16T11:05:00Z',
    updated_at: '2026-12-16T11:05:00Z',
  },
  {
    id: 103,
    library_section: 'people',
    person_id: 2,
    person_name: 'Elena Marchetti',
    artist_name: null,
    source_id: 1,
    source_name: 'Vogue',
    media_type: 'image',
    relative_path: 'People/Elena Marchetti/Vogue/Vogue Italia Colonade 004.jpg',
    filename: 'Vogue Italia Colonade 004.jpg',
    sha256: 'c6d3f8c29e7d34210c92817f6e5d4c3b2a109876543210fedcba987654321003',
    file_size: 3_124_800,
    mime_type: 'image/jpeg',
    width: 1400,
    height: 1866,
    duration_sec: null,
    fps: null,
    source_url: 'https://www.vogue.it/moda/gallery/milan-autumn-monograph',
    tags: ['editorial', 'architecture', 'portra'],
    thumb_url: PORTRAIT_ASSETS[1],
    preview_url: null,
    stream_url: PORTRAIT_ASSETS[1],
    is_favorite: true,
    created_at: '2026-12-19T09:15:00Z',
    updated_at: '2026-12-19T09:15:00Z',
  },
  {
    id: 104,
    library_section: 'people',
    person_id: 2,
    person_name: 'Elena Marchetti',
    artist_name: null,
    source_id: 3,
    source_name: 'Harpers Bazaar',
    media_type: 'image',
    relative_path: 'People/Elena Marchetti/Harpers Bazaar/Harpers Bazaar Milan 009.jpg',
    filename: 'Harpers Bazaar Milan 009.jpg',
    sha256: 'd7e4f8c29e7d34210c92817f6e5d4c3b2a109876543210fedcba987654321004',
    file_size: 2_890_300,
    mime_type: 'image/jpeg',
    width: 1200,
    height: 1600,
    duration_sec: null,
    fps: null,
    source_url: 'https://www.harpersbazaar.com/fashion/milan-editorial',
    tags: ['editorial', 'outerwear'],
    thumb_url: PORTRAIT_ASSETS[1],
    preview_url: null,
    stream_url: PORTRAIT_ASSETS[1],
    is_favorite: false,
    created_at: '2026-12-14T16:40:00Z',
    updated_at: '2026-12-14T16:40:00Z',
  },
  {
    id: 105,
    library_section: 'people',
    person_id: 3,
    person_name: 'Freja Lindqvist',
    artist_name: null,
    source_id: 4,
    source_name: 'Playboy',
    media_type: 'image',
    relative_path: 'People/Freja Lindqvist/Playboy/Playboy Noir Series 002.jpg',
    filename: 'Playboy Noir Series 002.jpg',
    sha256: 'e8f5f8c29e7d34210c92817f6e5d4c3b2a109876543210fedcba987654321005',
    file_size: 2_611_900,
    mime_type: 'image/jpeg',
    width: 1280,
    height: 1706,
    duration_sec: null,
    fps: null,
    source_url: 'https://www.playboy.com/gallery/noir-monograph',
    tags: ['monochrome', 'chiaroscuro', 'studio'],
    thumb_url: PORTRAIT_ASSETS[2],
    preview_url: null,
    stream_url: PORTRAIT_ASSETS[2],
    is_favorite: true,
    created_at: '2026-12-15T18:45:00Z',
    updated_at: '2026-12-15T18:45:00Z',
  },
  {
    id: 106,
    library_section: 'people',
    person_id: 4,
    person_name: 'Haruka Sato',
    artist_name: null,
    source_id: 5,
    source_name: 'GQ',
    media_type: 'image',
    relative_path: 'People/Haruka Sato/GQ/GQ Tokyo Concrete Study 007.jpg',
    filename: 'GQ Tokyo Concrete Study 007.jpg',
    sha256: 'f906f8c29e7d34210c92817f6e5d4c3b2a109876543210fedcba987654321006',
    file_size: 2_940_220,
    mime_type: 'image/jpeg',
    width: 1320,
    height: 1760,
    duration_sec: null,
    fps: null,
    source_url: 'https://www.gq.com/gallery/tokyo-concrete-lookbook',
    tags: ['architecture', 'editorial', 'minimal'],
    thumb_url: PORTRAIT_ASSETS[3],
    preview_url: null,
    stream_url: PORTRAIT_ASSETS[3],
    is_favorite: false,
    created_at: '2026-12-17T11:10:00Z',
    updated_at: '2026-12-17T11:10:00Z',
  },
  {
    id: 107,
    library_section: 'artists',
    person_id: null,
    person_name: null,
    artist_name: 'Atelier Kurokawa',
    source_id: null,
    source_name: null,
    media_type: 'image',
    relative_path: 'Artists/Atelier Kurokawa/concrete_plate_03.jpg',
    filename: 'concrete_plate_03.jpg',
    sha256: '0117f8c29e7d34210c92817f6e5d4c3b2a109876543210fedcba987654321007',
    file_size: 2_120_000,
    mime_type: 'image/jpeg',
    width: 1200,
    height: 1600,
    duration_sec: null,
    fps: null,
    source_url: null,
    tags: ['architecture', 'minimal'],
    thumb_url: PORTRAIT_ASSETS[3],
    preview_url: null,
    stream_url: PORTRAIT_ASSETS[3],
    is_favorite: false,
    created_at: '2026-12-12T08:00:00Z',
    updated_at: '2026-12-12T08:00:00Z',
  },
  {
    id: 108,
    library_section: 'unsorted',
    person_id: null,
    person_name: null,
    artist_name: null,
    source_id: null,
    source_name: null,
    media_type: 'image',
    relative_path: '_Unsorted/IMG_8492_unattributed.jpg',
    filename: 'IMG_8492_unattributed.jpg',
    sha256: '1228f8c29e7d34210c92817f6e5d4c3b2a109876543210fedcba987654321008',
    file_size: 1_845_300,
    mime_type: 'image/jpeg',
    width: 1200,
    height: 1600,
    duration_sec: null,
    fps: null,
    source_url: null,
    tags: ['triage'],
    thumb_url: PORTRAIT_ASSETS[2],
    preview_url: null,
    stream_url: PORTRAIT_ASSETS[2],
    is_favorite: false,
    created_at: '2026-12-20T07:30:00Z',
    updated_at: '2026-12-20T07:30:00Z',
  },
];

export const FALLBACK_HEALTH: HealthResponse = {
  status: 'preview',
  app: 'Centerfold',
  version: '0.4.0-phase4',
  database: {
    connected: false,
    path: '/config/centerfold.db',
    migration: '003_phase3_download_queue',
  },
  volumes: {
    config_dir: '/config',
    config_writable: true,
    media_dir: '/media',
    media_writable: true,
    sources_yaml_present: true,
  },
  tools: {
    ffmpeg: true,
    ffprobe: true,
    gallery_dl: true,
    yt_dlp: true,
    pillow: true,
  },
  classifier: {
    stages: ['stage1_rules', 'stage2_llm', 'stage3_ocr'],
    stage1_rule_count: DEFAULT_SOURCE_RULES.length,
  },
};

export function buildFallbackLayout(people: Person[], mediaCount = 0): SystemLayoutResponse {
  return {
    app_version: '0.4.0-phase4',
    migration_version: '003_phase3_download_queue',
    counts: {
      people: people.length,
      person_aliases: people.reduce((acc, p) => acc + p.aliases.length, 0),
      person_external_ids: people.reduce((acc, p) => acc + p.external_ids.length, 0),
      sources: DEFAULT_SOURCE_RULES.length,
      media_items: mediaCount,
      jobs: 0,
    },
    directories: {
      config: {
        root: '/config',
        database: '/config/centerfold.db',
        sources_yaml: '/config/sources.yaml',
        cookies: '/config/cookies.txt',
        thumbnails: '/config/cache/thumbnails',
        previews: '/config/cache/previews',
        providers_cache: '/config/cache/providers',
        logs: '/config/logs',
      },
      media: {
        root: '/data',
        people: '/data/People',
        artists: '/data/Artists',
        unsorted: '/data/_Unsorted',
        inbox: '/data/_Inbox',
      },
    },
    classifier_stages: ['stage1_rules', 'stage2_llm', 'stage3_ocr'],
    stage1_rule_count: DEFAULT_SOURCE_RULES.length,
    metadata_providers: [
      {
        provider_key: 'tmdb',
        display_name: 'TMDB (Celebs & Models)',
        category: 'celebs',
        enabled: true,
        configured: true,
        supports_trending: true,
      },
      {
        provider_key: 'babepedia',
        display_name: 'Babepedia (Models & Glamour)',
        category: 'models',
        enabled: true,
        configured: true,
        supports_trending: true,
      },
      {
        provider_key: 'stashdb',
        display_name: 'StashDB (Adult)',
        category: 'adult',
        enabled: true,
        configured: true,
        supports_trending: true,
      },
      {
        provider_key: 'reddit',
        display_name: 'Reddit Visual Feed',
        category: 'reddit',
        enabled: true,
        configured: true,
        supports_trending: true,
      },
    ],
  };
}

const VIDEO_EXTS = new Set(['.mp4', '.webm', '.mkv', '.mov', '.m4v', '.avi', '.wmv', '.flv']);

function sanitizeSegment(value: string, fallback = 'Unknown'): string {
  const cleaned = value
    .replace(/[<>:"/\\|?*\x00-\x1f]/g, ' ')
    .replace(/\.\./g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/^[. ]+|[. ]+$/g, '');
  return cleaned ? cleaned.slice(0, 160) : fallback;
}

function splitExt(filename: string): [string, string] {
  const idx = filename.lastIndexOf('.');
  if (idx <= 0) return [filename, ''];
  return [filename.slice(0, idx), filename.slice(idx).toLowerCase()];
}

function inferMediaKind(filename: string): MediaKind {
  const [, ext] = splitExt(filename);
  if (ext === '.gif') return 'gif';
  if (VIDEO_EXTS.has(ext)) return 'video';
  return 'image';
}

function buildCleanFilename(originalFilename: string, sourceName: string | null): string {
  const [rawStem, ext] = splitExt(originalFilename.trim() || 'media.jpg');
  const cleanStem = sanitizeSegment(rawStem.replace(/[_\s]+/g, ' '), 'media');
  if (sourceName) {
    const safeSource = sanitizeSegment(sourceName, '');
    if (safeSource && !cleanStem.toLowerCase().startsWith(safeSource.toLowerCase())) {
      return `${safeSource} ${cleanStem}${ext}`;
    }
  }
  return `${cleanStem}${ext}`;
}

export function runLocalStage1Classifier(
  req: ClassifierTestRequest,
  rules: SourceRule[] = DEFAULT_SOURCE_RULES,
): ClassifierTestResponse {
  const sorted = [...rules].sort((a, b) => b.priority - a.priority || a.name.localeCompare(b.name));
  let host = '';
  if (req.source_url) {
    try {
      host = new URL(req.source_url).hostname.toLowerCase();
    } catch {
      host = '';
    }
  }

  const haystack = [req.filename, req.title ?? '', req.description ?? '', (req.tags ?? []).join(' ')]
    .filter(Boolean)
    .join(' | ');
  const haystackLower = haystack.toLowerCase();

  let matched: SourceRule | null = null;
  let confidence = 0;
  let reason = 'No Stage 1 rule matched; routed to _General or _Unsorted';
  let stage = 'unclassified';

  if (host) {
    for (const rule of sorted) {
      const domain = rule.domains.find((d) => host === d || host.endsWith(`.${d}`));
      if (domain) {
        matched = rule;
        confidence = 0.98;
        reason = `URL domain matched '${domain}'`;
        stage = 'stage1_rules';
        break;
      }
    }
  }

  if (!matched) {
    for (const rule of sorted) {
      for (const pat of rule.patterns) {
        try {
          const rx = new RegExp(pat.replace(/^\(\?i\)/, ''), 'i');
          const m = haystack.match(rx);
          if (m) {
            matched = rule;
            confidence = 0.92;
            reason = `Regex matched '${m[0]}'`;
            stage = 'stage1_rules';
            break;
          }
        } catch {
          // ignore malformed regex
        }
      }
      if (matched) break;
    }
  }

  if (!matched) {
    for (const rule of sorted) {
      const kw = rule.keywords.find((k) => haystackLower.includes(k.toLowerCase()));
      if (kw) {
        matched = rule;
        confidence = 0.85;
        reason = `Keyword matched '${kw}'`;
        stage = 'stage1_rules';
        break;
      }
    }
  }

  const cleanFilename = buildCleanFilename(req.filename, matched?.name ?? null);
  const kind: MediaKind = req.media_kind ?? inferMediaKind(cleanFilename);
  const person = req.person_name?.trim() ? sanitizeSegment(req.person_name) : null;

  let relPath: string;
  if (person) {
    if (matched) {
      relPath = `People/${person}/${sanitizeSegment(matched.name)}/${cleanFilename}`;
    } else {
      const leaf = kind === 'image' ? 'Photos' : 'Clips';
      relPath = `People/${person}/_General/${leaf}/${cleanFilename}`;
    }
  } else {
    relPath = `_Unsorted/${cleanFilename}`;
  }

  return {
    source_slug: matched?.slug ?? null,
    source_name: matched?.name ?? null,
    source_category: matched?.category ?? null,
    stage,
    confidence,
    matched_rule: matched?.slug ?? null,
    matched_reason: reason,
    clean_filename: cleanFilename,
    media_kind: kind,
    destination_relative_path: relPath,
    destination_absolute_path: `/data/${relPath}`,
  };
}

export const DEFAULT_SOURCES_YAML_TEXT = `# Centerfold Stage 1 Source Classification Rules (/config/sources.yaml)
version: 1

rules:
  - slug: playboy
    name: Playboy
    category: publication
    priority: 100
    domains:
      - playboy.com
      - playboyplus.com
      - playboy.co.uk
    keywords:
      - playboy
      - playmate
      - centerfold
      - cyber girl
    patterns:
      - '(?i)\\bplayboy(?:\\s+(?:plus|magazine|shoot|issue|centerfold))?\\b'
      - '(?i)\\bpb[-_\\s]?(?:shoot|issue|set|pmoy|pmom)\\b'

  - slug: sports-illustrated
    name: Sports Illustrated
    category: publication
    priority: 96
    domains:
      - swimsuit.si.com
      - si.com
    keywords:
      - sports illustrated
      - si swimsuit
    patterns:
      - '(?i)\\b(?:sports\\s+illustrated|si\\s+swim(?:suit)?)\\b'

  - slug: maxim
    name: Maxim
    category: publication
    priority: 92
    domains:
      - maxim.com
    keywords:
      - maxim
      - maxim hot 100
    patterns:
      - '(?i)\\bmaxim(?:\\s+(?:magazine|shoot|issue|hot\\s*100|cover))?\\b'

  - slug: instagram
    name: Instagram
    category: social
    priority: 65
    domains:
      - instagram.com
      - instagr.am
      - cdninstagram.com
    keywords:
      - instagram
      - ig story
      - ig reel
    patterns:
      - '(?i)\\b(?:instagram|instastory|ig[-_\\s](?:story|reel|post|live))\\b'

  - slug: twitter-x
    name: Twitter X
    category: social
    priority: 62
    domains:
      - x.com
      - twitter.com
      - twimg.com
      - vxtwitter.com
      - fxtwitter.com
    keywords:
      - twitter
      - tweet
      - x.com
    patterns:
      - '(?i)\\b(?:twitter|tweet|x\\.com/[a-z0-9_]+/status)\\b'

  - slug: reddit
    name: Reddit
    category: social
    priority: 58
    domains:
      - reddit.com
      - old.reddit.com
      - redd.it
      - i.redd.it
      - v.redd.it
    keywords:
      - reddit
      - subreddit
      - r/gentlemanboners
      - r/celebs
      - r/oldschoolcool
    patterns:
      - '(?i)\\br/[a-z0-9_]{2,32}\\b'
      - '(?i)\\b(?:reddit|redd\\.it)\\b'
`;

export const INITIAL_PREVIEW_DOWNLOAD_JOBS: JobRecord[] = [
  {
    id: 'download-a91f4c8201e4',
    job_type: 'download',
    status: 'completed',
    payload: {
      url: 'https://www.instagram.com/p/C8editorial99/',
      domain: 'instagram.com',
      requested_tool: 'auto',
      resolved_tool: 'gallery-dl',
      person_id: 1,
      person_name: 'Claire Delacroix',
      source_override: null,
    },
    result: {
      tool: 'gallery-dl',
      used_cookies: true,
      staged_files: 6,
      imported: 5,
      duplicates_skipped: 1,
      thumbnails_generated: 5,
      previews_generated: 0,
      errors: 0,
      inbox_cleaned: true,
    },
    progress_current: 6,
    progress_total: 6,
    attempt_count: 1,
    max_attempts: 3,
    next_retry_at: null,
    target_domain: 'instagram.com',
    error_message: null,
    created_at: '2026-12-20T08:40:00Z',
    started_at: '2026-12-20T08:40:01Z',
    finished_at: '2026-12-20T08:40:14Z',
    logs: [
      {
        id: 1,
        level: 'INFO',
        message: 'Starting gallery-dl into /data/_Inbox/download-a91f4c8201e4/ (cookies=enabled, metadata=enabled).',
        created_at: '2026-12-20T08:40:01Z',
      },
      {
        id: 2,
        level: 'INFO',
        message: '[gallery-dl] /data/_Inbox/download-a91f4c8201e4/instagram_349201_01.jpg',
        created_at: '2026-12-20T08:40:05Z',
      },
      {
        id: 3,
        level: 'WARNING',
        message: "[DUPLICATE] Skipped 'instagram_349201_06.jpg' (matches 'People/Claire Delacroix/Instagram/Instagram 349201 06.jpg').",
        created_at: '2026-12-20T08:40:12Z',
      },
      {
        id: 4,
        level: 'INFO',
        message: 'Cleaned staging directory /data/_Inbox/download-a91f4c8201e4/.',
        created_at: '2026-12-20T08:40:14Z',
      },
    ],
  },
  {
    id: 'download-b42d901e77aa',
    job_type: 'download',
    status: 'failed',
    payload: {
      url: 'https://www.reddit.com/r/OldSchoolCool/comments/example_shoot/',
      domain: 'reddit.com',
      requested_tool: 'auto',
      resolved_tool: 'gallery-dl',
      person_id: null,
      person_name: null,
      source_override: null,
    },
    result: {},
    progress_current: 0,
    progress_total: 0,
    attempt_count: 3,
    max_attempts: 3,
    next_retry_at: null,
    target_domain: 'reddit.com',
    error_message: 'gallery-dl failed (code 1): HTTP 429 Too Many Requests — configure /config/cookies.txt to authenticate.',
    created_at: '2026-12-20T08:52:00Z',
    started_at: '2026-12-20T08:52:02Z',
    finished_at: '2026-12-20T08:52:38Z',
    logs: [
      {
        id: 1,
        level: 'INFO',
        message: 'Attempt 3/3 using gallery-dl for https://www.reddit.com/r/OldSchoolCool/comments/example_shoot/',
        created_at: '2026-12-20T08:52:30Z',
      },
      {
        id: 2,
        level: 'ERROR',
        message: '[gallery-dl] error: HTTP 429 Too Many Requests',
        created_at: '2026-12-20T08:52:38Z',
      },
    ],
  },
];

export const INITIAL_PREVIEW_PROVIDERS_CONFIG: ProvidersConfigResponse = {
  path: '/config/providers.json',
  tmdb: {
    enabled: true,
    has_api_key: true,
    api_key_hint: '••••prev',
    include_adult: false,
  },
  stashdb: {
    enabled: true,
    has_api_key: true,
    api_key_hint: '••••demo',
    endpoint: 'https://stashdb.org/graphql',
  },
  reddit: {
    enabled: true,
    subreddits: ['gentlemanboners', 'OldSchoolCool', 'celebs', 'portraits'],
    timeframe: 'week',
    posts_per_subreddit: 10,
  },
  babepedia: {
    enabled: true,
    rate_limit_sec: 1.5,
    cache_ttl_hours: 24,
  },
};

export const INITIAL_PREVIEW_DISCOVER_BOARDS: DiscoverBoard[] = [
  {
    id: 'rising-actresses',
    name: 'Rising Actresses',
    description: 'Female actors & celebs on TMDB aged 24 or under.',
    providers: ['tmdb'],
    gender: 'female',
    min_age: 18,
    max_age: 24,
    min_scenes: null,
    min_upvotes: null,
    reddit_timeframe: null,
    subreddits: [],
    sort_by: 'trending',
    hide_followed: false,
    is_preset: true,
    created_at: '2026-12-20T09:00:00Z',
    updated_at: '2026-12-20T09:00:00Z',
  },
  {
    id: 'stashdb-veterans',
    name: 'StashDB Top Performers',
    description: 'Female performers on StashDB with at least 25 indexed scenes.',
    providers: ['stashdb'],
    gender: 'female',
    min_age: null,
    max_age: null,
    min_scenes: 25,
    min_upvotes: null,
    reddit_timeframe: null,
    subreddits: [],
    sort_by: 'scene_count',
    hide_followed: false,
    is_preset: true,
    created_at: '2026-12-20T09:00:00Z',
    updated_at: '2026-12-20T09:00:00Z',
  },
  {
    id: 'stashdb-newcomers',
    name: 'StashDB Newcomers',
    description: 'Female performers on StashDB aged 25 or under, newest first.',
    providers: ['stashdb'],
    gender: 'female',
    min_age: 18,
    max_age: 25,
    min_scenes: null,
    min_upvotes: null,
    reddit_timeframe: null,
    subreddits: [],
    sort_by: 'newest',
    hide_followed: false,
    is_preset: true,
    created_at: '2026-12-20T09:00:00Z',
    updated_at: '2026-12-20T09:00:00Z',
  },
  {
    id: 'reddit-top-week',
    name: 'Reddit Weekly Highlights',
    description: 'Top subreddit posts from the last week with at least 5 upvotes.',
    providers: ['reddit'],
    gender: 'any',
    min_age: null,
    max_age: null,
    min_scenes: null,
    min_upvotes: 5,
    reddit_timeframe: 'week',
    subreddits: [],
    sort_by: 'upvotes',
    hide_followed: false,
    is_preset: true,
    created_at: '2026-12-20T09:00:00Z',
    updated_at: '2026-12-20T09:00:00Z',
  },
];

export const INITIAL_PREVIEW_DISCOVER_CARDS: DiscoverCard[] = [
  {
    provider: 'tmdb',
    category: 'celebs',
    external_id: '224513',
    display_name: 'Camille Laurent',
    aliases: ['C. Laurent', 'Camille L.'],
    thumbnail_url: PORTRAIT_ASSETS[0],
    country: 'France',
    gender: 'female',
    birthdate: '2004-05-18',
    age: 22,
    scene_count: null,
    summary: 'Acting · La Nuit Claire, Atelier Monochrome',
    url: 'https://www.themoviedb.org/person/224513',
    source_urls: ['https://www.instagram.com/camillelaurent/'],
    subreddit: null,
    post_title: null,
    score: null,
    resolved_provider: null,
    resolved_external_id: null,
    in_library: false,
    is_followed: false,
    local_person_id: null,
  },
  {
    provider: 'babepedia',
    category: 'models',
    external_id: 'Sofia_Gomez',
    display_name: 'Sofia Gomez',
    aliases: ['sofiiiiagomez'],
    thumbnail_url: PORTRAIT_ASSETS[3],
    country: 'United States',
    gender: 'female',
    birthdate: '2002-09-12',
    age: 24,
    scene_count: null,
    summary: 'Babepedia Top 100 · Cosplayer, Model, Influencer',
    url: 'https://www.babepedia.com/babe/Sofia_Gomez',
    source_urls: [
      'https://instagram.com/sofiiiiagomez',
      'https://x.com/sofiiiiagomezzz',
      'https://www.tiktok.com/@sofiiiiagomez',
    ],
    subreddit: null,
    post_title: null,
    score: null,
    resolved_provider: null,
    resolved_external_id: null,
    in_library: false,
    is_followed: false,
    local_person_id: null,
  },
  {
    provider: 'stashdb',
    category: 'adult',
    external_id: '7f11b40a-2e1b-4d09-8f42-10c92817f6e5',
    display_name: 'Valentina Rossini',
    aliases: ['Val Rossini', 'V. Rossini'],
    thumbnail_url: PORTRAIT_ASSETS[1],
    country: 'Italy',
    gender: 'female',
    birthdate: '1997-04-08',
    age: 29,
    scene_count: 64,
    summary: 'IT · 2019–present · Editorial & Studio',
    url: 'https://stashdb.org/performers/7f11b40a-2e1b-4d09-8f42-10c92817f6e5',
    source_urls: [
      'https://www.instagram.com/valentinarossini/',
      'https://x.com/valrossini',
    ],
    subreddit: null,
    post_title: null,
    score: null,
    resolved_provider: null,
    resolved_external_id: null,
    in_library: false,
    is_followed: false,
    local_person_id: null,
  },
  {
    provider: 'reddit',
    category: 'reddit',
    external_id: '19abx72',
    display_name: 'Freja Lindqvist',
    aliases: ['Freja L.'],
    thumbnail_url: PORTRAIT_ASSETS[2],
    country: 'Sweden',
    gender: 'female',
    birthdate: '1999-11-04',
    age: 27,
    scene_count: null,
    summary: 'r/portraits · matched via TMDB · 4,820 pts',
    url: 'https://www.reddit.com/r/portraits/comments/19abx72/freja_lindqvist_monochrome_study/',
    source_urls: [
      'https://www.reddit.com/r/portraits/comments/19abx72/freja_lindqvist_monochrome_study/',
    ],
    subreddit: 'portraits',
    post_title: 'Freja Lindqvist - Monochrome Studio Monograph (35mm)',
    score: 4820,
    resolved_provider: 'tmdb',
    resolved_external_id: '904112',
    in_library: true,
    is_followed: false,
    local_person_id: 3,
  },
  {
    provider: 'tmdb',
    category: 'celebs',
    external_id: '149281',
    display_name: 'Claire Delacroix',
    aliases: ['Claire D.', 'C. Delacroix'],
    thumbnail_url: PORTRAIT_ASSETS[0],
    country: 'France',
    gender: 'female',
    birthdate: '1994-06-14',
    age: 32,
    scene_count: null,
    summary: 'Acting · Cinema Monograph, Paris Vogue Issue',
    url: 'https://www.themoviedb.org/person/149281',
    source_urls: ['https://www.instagram.com/clairedelacroix/'],
    subreddit: null,
    post_title: null,
    score: null,
    resolved_provider: null,
    resolved_external_id: null,
    in_library: true,
    is_followed: true,
    local_person_id: 1,
  },
  {
    provider: 'reddit',
    category: 'reddit',
    external_id: '19cdy41',
    display_name: 'Naomi Takahashi',
    aliases: ['Takahashi Naomi'],
    thumbnail_url: PORTRAIT_ASSETS[3],
    country: 'Japan',
    gender: 'female',
    birthdate: '1995-02-19',
    age: 31,
    scene_count: null,
    summary: 'r/OldSchoolCool · matched via TMDB · 3,190 pts',
    url: 'https://www.reddit.com/r/OldSchoolCool/comments/19cdy41/naomi_takahashi_tokyo_editorial/',
    source_urls: [
      'https://www.reddit.com/r/OldSchoolCool/comments/19cdy41/naomi_takahashi_tokyo_editorial/',
    ],
    subreddit: 'OldSchoolCool',
    post_title: '[1998] Naomi Takahashi for GQ Tokyo Architectural Lookbook',
    score: 3190,
    resolved_provider: 'tmdb',
    resolved_external_id: '782341',
    in_library: false,
    is_followed: false,
    local_person_id: null,
  },
  {
    provider: 'stashdb',
    category: 'adult',
    external_id: 'a91c301e-8841-42fa-9c9a-510d8a9f2210',
    display_name: 'Sienna Moreau',
    aliases: ['Sienna M.', 'S. Moreau'],
    thumbnail_url: PORTRAIT_ASSETS[2],
    country: 'Canada',
    gender: 'female',
    birthdate: '2003-08-22',
    age: 23,
    scene_count: 14,
    summary: 'CA · 2023–present · Noir Portraiture',
    url: 'https://stashdb.org/performers/a91c301e-8841-42fa-9c9a-510d8a9f2210',
    source_urls: ['https://x.com/siennamoreau'],
    subreddit: null,
    post_title: null,
    score: null,
    resolved_provider: null,
    resolved_external_id: null,
    in_library: false,
    is_followed: false,
    local_person_id: null,
  },
];

export function buildPreviewDiscoverProfile(card: DiscoverCard): DiscoverProfilePreview {
  const extProvider =
    card.resolved_provider === 'tmdb' || card.provider === 'tmdb'
      ? 'tmdb_id'
      : card.resolved_provider === 'babepedia' || card.provider === 'babepedia'
        ? 'babepedia_slug'
        : card.resolved_provider === 'stashdb' || card.provider === 'stashdb'
          ? 'stashdb_id'
          : 'reddit_post';
  const extId = card.resolved_external_id ?? card.external_id;

  return {
    provider: card.resolved_provider ?? card.provider,
    category: card.category,
    external_id: extId,
    display_name: card.display_name,
    aliases: card.aliases,
    bio: card.post_title
      ? `Discovered via r/${card.subreddit ?? 'portraits'} ("${card.post_title}") and resolved against ${
          (card.resolved_provider ?? card.provider).toUpperCase()
        }. Following creates /data/People/${card.display_name}/ and saves aliases, portrait, and external IDs.`
      : `${card.display_name} — ${card.summary ?? 'Indexed subject profile'}. Following creates /data/People/${card.display_name}/, imports the portrait into _General/Photos, and stores all linked external IDs.`,
    birthdate: card.provider === 'tmdb' ? '1992-06-14' : '1996-03-22',
    country: card.country,
    avatar_url: card.thumbnail_url,
    cover_url: card.thumbnail_url,
    external_ids: [
      {
        provider: extProvider,
        external_id: extId,
        url: card.url,
      },
      ...card.source_urls
        .filter((u) => u.includes('instagram.com') || u.includes('x.com'))
        .map((u) => ({
          provider: u.includes('instagram.com') ? 'instagram' : 'twitter',
          external_id: u.replace(/\/$/, '').split('/').pop() ?? card.display_name.toLowerCase(),
          url: u,
        })),
    ],
    source_urls: card.source_urls,
    raw_metadata: {
      source_provider: card.provider,
      subreddit: card.subreddit,
    },
    in_library: card.in_library,
    is_followed: card.is_followed,
    local_person_id: card.local_person_id,
  };
}

export const INITIAL_PREVIEW_INTEGRATIONS_CONFIG: IntegrationsConfigResponse = {
  path: '/config/integrations.json',
  stash: {
    enabled: true,
    url: 'http://stash:9999',
    has_api_key: true,
    api_key_hint: '••••stsh',
  },
  whisparr: {
    enabled: true,
    url: 'http://whisparr:6969',
    has_api_key: true,
    api_key_hint: '••••whsp',
    root_folder_path: '/media/scenes',
    quality_profile_id: 1,
  },
};

export function buildPreviewStashScenes(
  person: Person,
  cfg: IntegrationsConfigResponse,
): StashPersonScenesResponse {
  if (!cfg.stash.enabled || !cfg.stash.url) {
    return {
      enabled: cfg.stash.enabled,
      configured: Boolean(cfg.stash.url),
      matched: false,
      match_method: null,
      stash_id_cached: false,
      stash_performer_id: null,
      stash_performer_name: null,
      stash_performer_url: null,
      total: 0,
      page: 1,
      per_page: 24,
      scenes: [],
      error: null,
    };
  }

  const stashExt = person.external_ids.find((e) => e.provider === 'stash_id');
  const stashDbExt = person.external_ids.find((e) => e.provider === 'stashdb_id');
  if (!stashExt && !stashDbExt) {
    return {
      enabled: true,
      configured: true,
      matched: false,
      match_method: null,
      stash_id_cached: false,
      stash_performer_id: null,
      stash_performer_name: null,
      stash_performer_url: null,
      total: 0,
      page: 1,
      per_page: 24,
      scenes: [],
      error: null,
    };
  }

  const base = cfg.stash.url.replace(/\/$/, '');
  const perfId = stashExt?.external_id || String(person.id * 10 + 4);
  return {
    enabled: true,
    configured: true,
    matched: true,
    match_method: stashExt ? 'stash_id' : 'stashdb_id',
    stash_id_cached: !stashExt,
    stash_performer_id: perfId,
    stash_performer_name: person.display_name,
    stash_performer_url: `${base}/performers/${perfId}`,
    total: 2,
    page: 1,
    per_page: 24,
    scenes: [
      {
        id: `${person.id}01`,
        title: `${person.display_name} — Studio Monograph Reel I`,
        date: '2025-11-14',
        duration_sec: 1642,
        width: 3840,
        height: 2160,
        resolution: '4K',
        studio_name: 'Atelier Noir Studios',
        rating100: 92,
        organized: true,
        tags: ['4K', 'Studio', 'Editorial'],
        screenshot_url: person.avatar_thumb_url || PORTRAIT_ASSETS[1],
        preview_url: null,
        stream_url: null,
        stash_url: `${base}/scenes/${person.id}01`,
      },
      {
        id: `${person.id}02`,
        title: `${person.display_name} — Milan Behind the Lens`,
        date: '2025-07-08',
        duration_sec: 985,
        width: 1920,
        height: 1080,
        resolution: '1080p',
        studio_name: 'Lumina Cinema',
        rating100: 88,
        organized: true,
        tags: ['1080p', 'Backstage'],
        screenshot_url: person.preview_portrait_url || PORTRAIT_ASSETS[3],
        preview_url: null,
        stream_url: null,
        stash_url: `${base}/scenes/${person.id}02`,
      },
    ],
    error: null,
  };
}

export function buildPreviewWhisparrStatus(
  person: Person,
  cfg: IntegrationsConfigResponse,
  overrideState?: 'monitored' | 'unmonitored',
): WhisparrPerformerStatusResponse {
  if (!cfg.whisparr.enabled || !cfg.whisparr.url || !cfg.whisparr.has_api_key) {
    return {
      enabled: cfg.whisparr.enabled,
      configured: Boolean(cfg.whisparr.url && cfg.whisparr.has_api_key),
      status: 'unconfigured',
      match_method: null,
      whisparr_id: null,
      foreign_id: null,
      full_name: null,
      monitored: false,
      quality_profile_id: null,
      root_folder_path: null,
      whisparr_url: null,
      can_add: false,
      error: null,
    };
  }

  const base = cfg.whisparr.url.replace(/\/$/, '');
  const whisparrExt = person.external_ids.find((e) => e.provider === 'whisparr_id');
  const stashDbExt = person.external_ids.find((e) => e.provider === 'stashdb_id');

  if (overrideState) {
    const wid = Number(whisparrExt?.external_id?.replace(/\D/g, '') || person.id + 50);
    return {
      enabled: true,
      configured: true,
      status: overrideState,
      match_method: 'whisparr_id',
      whisparr_id: wid,
      foreign_id: stashDbExt?.external_id || `preview-uuid-${person.id}`,
      full_name: person.display_name,
      monitored: overrideState === 'monitored',
      quality_profile_id: cfg.whisparr.quality_profile_id ?? 1,
      root_folder_path: cfg.whisparr.root_folder_path || '/media/scenes',
      whisparr_url: `${base}/performer/${stashDbExt?.external_id || wid}`,
      can_add: false,
      error: null,
    };
  }

  if (whisparrExt) {
    const wid = Number(whisparrExt.external_id.replace(/\D/g, '') || person.id + 50);
    return {
      enabled: true,
      configured: true,
      status: person.is_followed ? 'monitored' : 'unmonitored',
      match_method: 'whisparr_id',
      whisparr_id: wid,
      foreign_id: stashDbExt?.external_id || null,
      full_name: person.display_name,
      monitored: person.is_followed,
      quality_profile_id: cfg.whisparr.quality_profile_id ?? 1,
      root_folder_path: cfg.whisparr.root_folder_path || '/media/scenes',
      whisparr_url: `${base}/performer/${stashDbExt?.external_id || wid}`,
      can_add: false,
      error: null,
    };
  }

  return {
    enabled: true,
    configured: true,
    status: 'not_in_whisparr',
    match_method: null,
    whisparr_id: null,
    foreign_id: stashDbExt?.external_id || null,
    full_name: person.display_name,
    monitored: false,
    quality_profile_id: null,
    root_folder_path: null,
    whisparr_url: null,
    can_add: true,
    error: null,
  };
}

export const INITIAL_PREVIEW_DOWNLOAD_PROFILES: DownloadSourceProfile[] = [
  {
    slug: 'default',
    display_name: 'Global Default',
    domains: [],
    enabled: true,
    preferred_tool: 'auto',
    max_items: 200,
    sleep_request_sec: 1.0,
    media_filter: 'all',
    use_archive: true,
    max_filesize_mb: null,
    notes: 'Fallback policy applied to any domain without its own source profile.',
    is_builtin: true,
    updated_at: '2026-12-20T10:00:00Z',
  },
  {
    slug: 'instagram',
    display_name: 'Instagram',
    domains: ['instagram.com', 'instagr.am'],
    enabled: true,
    preferred_tool: 'gallery-dl',
    max_items: 100,
    sleep_request_sec: 2.5,
    media_filter: 'all',
    use_archive: true,
    max_filesize_mb: null,
    notes: 'Caps each Instagram pull at 100 items with polite 2.5s pacing and archive tracking.',
    is_builtin: true,
    updated_at: '2026-12-20T10:00:00Z',
  },
  {
    slug: 'twitter',
    display_name: 'Twitter / X',
    domains: ['x.com', 'twitter.com', 'fxtwitter.com', 'vxtwitter.com'],
    enabled: true,
    preferred_tool: 'gallery-dl',
    max_items: 150,
    sleep_request_sec: 1.5,
    media_filter: 'all',
    use_archive: true,
    max_filesize_mb: null,
    notes: 'Incremental timeline sync capped at 150 media posts per run.',
    is_builtin: true,
    updated_at: '2026-12-20T10:00:00Z',
  },
  {
    slug: 'reddit',
    display_name: 'Reddit',
    domains: ['reddit.com', 'old.reddit.com', 'redd.it', 'i.redd.it', 'v.redd.it'],
    enabled: true,
    preferred_tool: 'gallery-dl',
    max_items: 100,
    sleep_request_sec: 1.5,
    media_filter: 'all',
    use_archive: true,
    max_filesize_mb: null,
    notes: 'Pulls up to 100 gallery or image posts per subreddit/profile run.',
    is_builtin: true,
    updated_at: '2026-12-20T10:00:00Z',
  },
  {
    slug: 'tiktok',
    display_name: 'TikTok',
    domains: ['tiktok.com', 'vm.tiktok.com'],
    enabled: true,
    preferred_tool: 'yt-dlp',
    max_items: 50,
    sleep_request_sec: 2.0,
    media_filter: 'videos',
    use_archive: true,
    max_filesize_mb: 500,
    notes: 'Downloads up to 50 recent clips per run via yt-dlp.',
    is_builtin: true,
    updated_at: '2026-12-20T10:00:00Z',
  },
  {
    slug: 'youtube',
    display_name: 'YouTube',
    domains: ['youtube.com', 'youtu.be'],
    enabled: true,
    preferred_tool: 'yt-dlp',
    max_items: 25,
    sleep_request_sec: 1.5,
    media_filter: 'videos',
    use_archive: true,
    max_filesize_mb: 2048,
    notes: 'Caps channel/playlist checks at 25 videos and 2 GB per video.',
    is_builtin: true,
    updated_at: '2026-12-20T10:00:00Z',
  },
  {
    slug: 'redgifs',
    display_name: 'RedGifs',
    domains: ['redgifs.com'],
    enabled: true,
    preferred_tool: 'gallery-dl',
    max_items: 50,
    sleep_request_sec: 1.5,
    media_filter: 'videos',
    use_archive: true,
    max_filesize_mb: 500,
    notes: 'Routes RedGifs creators, niches, searches, and clips through gallery-dl (up to 50 items per check).',
    is_builtin: true,
    updated_at: '2026-12-20T10:00:00Z',
  },
];

export const INITIAL_PREVIEW_SCHEDULES: DownloadSchedule[] = [
  {
    id: 1,
    name: 'All Followed Instagram Profiles',
    scope_type: 'source',
    person_id: null,
    person_name: null,
    source_slug: 'instagram',
    urls: [],
    tool: 'auto',
    interval_minutes: 1440,
    max_items_override: 100,
    enabled: true,
    last_run_at: '2026-12-20T06:00:00Z',
    next_run_at: '2026-12-21T06:00:00Z',
    last_status: 'queued',
    last_job_ids: ['download-a91f4c8201e4'],
    last_error: null,
    created_at: '2026-12-18T10:00:00Z',
    updated_at: '2026-12-20T06:00:00Z',
  },
  {
    id: 2,
    name: 'Claire Delacroix — Instagram',
    scope_type: 'person',
    person_id: 1,
    person_name: 'Claire Delacroix',
    source_slug: 'instagram',
    urls: ['https://www.instagram.com/clairedelacroix/'],
    tool: 'gallery-dl',
    interval_minutes: 60,
    max_items_override: 25,
    enabled: true,
    last_run_at: '2026-12-20T08:40:00Z',
    next_run_at: '2026-12-20T09:40:00Z',
    last_status: 'queued',
    last_job_ids: ['download-a91f4c8201e4'],
    last_error: null,
    created_at: '2026-12-18T12:00:00Z',
    updated_at: '2026-12-20T08:40:00Z',
  },
  {
    id: 3,
    name: 'r/portraits Weekly Archive',
    scope_type: 'url',
    person_id: null,
    person_name: null,
    source_slug: 'reddit',
    urls: ['https://www.reddit.com/r/portraits/top/?t=week'],
    tool: 'gallery-dl',
    interval_minutes: 10080,
    max_items_override: 60,
    enabled: false,
    last_run_at: null,
    next_run_at: '2026-12-27T10:00:00Z',
    last_status: null,
    last_job_ids: [],
    last_error: null,
    created_at: '2026-12-19T14:00:00Z',
    updated_at: '2026-12-19T14:00:00Z',
  },
];

export const INITIAL_PREVIEW_HUB_TAGS: HubTag[] = [
  {
    id: 1,
    name: 'monochrome',
    slug: 'monochrome',
    source: 'local',
    external_id: null,
    description: 'Black-and-white editorial prints and silver gelatin tonal studies.',
    aliases: ['b&w', 'black and white'],
    category: 'Style',
    local_media_count: 3,
    local_people_count: 2,
    external_scene_count: 0,
    external_performer_count: 0,
    created_at: '2026-12-18T10:00:00Z',
    updated_at: '2026-12-20T09:00:00Z',
  },
  {
    id: 2,
    name: 'editorial',
    slug: 'editorial',
    source: 'local',
    external_id: null,
    description: 'Publication lookbooks and magazine feature spreads.',
    aliases: ['magazine', 'lookbook'],
    category: 'Publication',
    local_media_count: 3,
    local_people_count: 2,
    external_scene_count: 14,
    external_performer_count: 6,
    created_at: '2026-12-18T10:00:00Z',
    updated_at: '2026-12-20T09:00:00Z',
  },
  {
    id: 3,
    name: '4K Studio',
    slug: '4k-studio',
    source: 'stash',
    external_id: 'stash-tag-101',
    description: 'Synced from Stash GraphQL — high-resolution 2160p studio productions.',
    aliases: ['UHD', '2160p'],
    category: 'Quality',
    local_media_count: 0,
    local_people_count: 2,
    external_scene_count: 42,
    external_performer_count: 11,
    created_at: '2026-12-19T08:00:00Z',
    updated_at: '2026-12-20T08:00:00Z',
  },
  {
    id: 4,
    name: 'Behind the Lens',
    slug: 'behind-the-lens',
    source: 'stash',
    external_id: 'stash-tag-104',
    description: 'Synced from Stash GraphQL — backstage, lighting tests, and interviews.',
    aliases: ['BTS', 'Backstage'],
    category: 'Format',
    local_media_count: 0,
    local_people_count: 1,
    external_scene_count: 19,
    external_performer_count: 7,
    created_at: '2026-12-19T08:00:00Z',
    updated_at: '2026-12-20T08:00:00Z',
  },
  {
    id: 5,
    name: 'architecture',
    slug: 'architecture',
    source: 'sidecar',
    external_id: null,
    description: 'Extracted from gallery-dl sidecar metadata hashtags and editorial captions.',
    aliases: ['brutalist', 'concrete'],
    category: 'Setting',
    local_media_count: 3,
    local_people_count: 2,
    external_scene_count: 0,
    external_performer_count: 0,
    created_at: '2026-12-19T12:00:00Z',
    updated_at: '2026-12-20T08:30:00Z',
  },
  {
    id: 6,
    name: 'Runway Model',
    slug: 'runway-model',
    source: 'babepedia',
    external_id: null,
    description: 'Extracted from Babepedia subject professions and external metadata.',
    aliases: ['Fashion Model'],
    category: 'Profession',
    local_media_count: 0,
    local_people_count: 2,
    external_scene_count: 0,
    external_performer_count: 0,
    created_at: '2026-12-19T12:00:00Z',
    updated_at: '2026-12-20T08:30:00Z',
  },
  {
    id: 7,
    name: 'Glamour',
    slug: 'glamour',
    source: 'stashdb',
    external_id: 'stashdb-tag-771',
    description: 'Synced from StashDB tag taxonomy.',
    aliases: ['Glamour Photography'],
    category: 'Genre',
    local_media_count: 0,
    local_people_count: 1,
    external_scene_count: 318,
    external_performer_count: 54,
    created_at: '2026-12-19T15:00:00Z',
    updated_at: '2026-12-20T08:30:00Z',
  },
  {
    id: 8,
    name: 'studio',
    slug: 'studio',
    source: 'local',
    external_id: null,
    description: 'Controlled strobe and darkroom studio portraiture.',
    aliases: [],
    category: 'Setting',
    local_media_count: 2,
    local_people_count: 2,
    external_scene_count: 8,
    external_performer_count: 4,
    created_at: '2026-12-18T10:00:00Z',
    updated_at: '2026-12-20T08:30:00Z',
  },
];

const PREVIEW_NON_DOWNLOADABLE_PROVIDERS = new Set([
  'tmdb',
  'tmdb_id',
  'stashdb',
  'stashdb_id',
  'stash',
  'stash_id',
  'whisparr',
  'whisparr_id',
  'babepedia',
  'babepedia_slug',
  'imdb',
  'imdb_id',
  'reddit_post',
]);

const PREVIEW_NON_DOWNLOADABLE_HOSTS = new Set([
  'themoviedb.org',
  'stashdb.org',
  'babepedia.com',
  'imdb.com',
  'wikipedia.org',
]);

const PREVIEW_PLATFORM_TEMPLATES: Record<
  string,
  { slug: string; label: string; toUrl: (handle: string) => string }
> = {
  instagram: { slug: 'instagram', label: 'Instagram', toUrl: (h) => `https://www.instagram.com/${h}/` },
  ig: { slug: 'instagram', label: 'Instagram', toUrl: (h) => `https://www.instagram.com/${h}/` },
  twitter: { slug: 'twitter', label: 'Twitter / X', toUrl: (h) => `https://x.com/${h}` },
  x: { slug: 'twitter', label: 'Twitter / X', toUrl: (h) => `https://x.com/${h}` },
  tiktok: { slug: 'tiktok', label: 'TikTok', toUrl: (h) => `https://www.tiktok.com/@${h}` },
  reddit: {
    slug: 'reddit',
    label: 'Reddit',
    toUrl: (h) =>
      h.toLowerCase().startsWith('r/')
        ? `https://www.reddit.com/r/${h.slice(2)}/`
        : `https://www.reddit.com/user/${h.replace(/^u\//i, '')}/`,
  },
  youtube: { slug: 'youtube', label: 'YouTube', toUrl: (h) => `https://www.youtube.com/@${h}` },
  redgifs: { slug: 'redgifs', label: 'RedGifs', toUrl: (h) => `https://www.redgifs.com/users/${h}` },
  patreon: { slug: 'patreon', label: 'Patreon', toUrl: (h) => `https://www.patreon.com/${h}` },
  onlyfans: { slug: 'onlyfans', label: 'OnlyFans', toUrl: (h) => `https://onlyfans.com/${h}` },
  bluesky: {
    slug: 'bluesky',
    label: 'Bluesky',
    toUrl: (h) => `https://bsky.app/profile/${h.includes('.') ? h : `${h}.bsky.social`}`,
  },
  threads: { slug: 'threads', label: 'Threads', toUrl: (h) => `https://www.threads.net/@${h}` },
};

function canonicalPreviewUrlKey(raw: string): string {
  try {
    const parsed = new URL(raw);
    let host = parsed.hostname.toLowerCase().replace(/^(www\.|m\.|mobile\.)/, '');
    if (host === 'twitter.com') host = 'x.com';
    if (host === 'instagr.am') host = 'instagram.com';
    return `${host}${parsed.pathname.replace(/\/$/, '').toLowerCase()}`;
  } catch {
    return raw.trim().toLowerCase();
  }
}

export function detectPreviewDownloadSourcesForPerson(
  person: Person,
  existingSchedules: DownloadSchedule[],
  profiles: DownloadSourceProfile[],
  extraSourceUrls: string[] = [],
): DownloadSchedule[] {
  const existingKeys = new Set<string>();
  for (const s of existingSchedules) {
    if (s.person_id !== person.id) continue;
    for (const u of s.urls) {
      if (u.trim()) existingKeys.add(canonicalPreviewUrlKey(u));
    }
  }

  let nextId = existingSchedules.reduce((m, s) => Math.max(m, s.id), 0) + 1;
  const now = new Date().toISOString();
  const created: DownloadSchedule[] = [];

  const registerUrl = (rawUrl: string, fallbackSlug: string | null, fallbackLabel: string) => {
    let parsed: URL;
    try {
      parsed = new URL(rawUrl);
    } catch {
      return;
    }
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return;
    const cleanHost = parsed.hostname.toLowerCase().replace(/^(www\.|m\.|mobile\.)/, '');
    if (
      cleanHost === 'localhost' ||
      PREVIEW_NON_DOWNLOADABLE_HOSTS.has(cleanHost) ||
      Array.from(PREVIEW_NON_DOWNLOADABLE_HOSTS).some((d) => cleanHost.endsWith(`.${d}`))
    ) {
      return;
    }

    const key = canonicalPreviewUrlKey(parsed.toString());
    if (existingKeys.has(key)) return;
    existingKeys.add(key);

    const matchedProfile = profiles.find(
      (p) =>
        p.slug !== 'default' &&
        p.enabled &&
        (p.slug === fallbackSlug ||
          p.domains.some((d) => cleanHost === d || cleanHost.endsWith(`.${d}`))),
    );
    const defaultProfile = profiles.find((p) => p.slug === 'default');
    const resolvedProfile = matchedProfile ?? defaultProfile;
    const slug = matchedProfile?.slug ?? fallbackSlug ?? cleanHost.split('.')[0] ?? 'default';
    const label = matchedProfile?.display_name ?? fallbackLabel;

    created.push({
      id: nextId++,
      name: `${person.display_name} — ${label}`.slice(0, 120),
      scope_type: 'person',
      person_id: person.id,
      person_name: person.display_name,
      source_slug: slug,
      urls: [parsed.toString()],
      tool: resolvedProfile?.preferred_tool ?? 'auto',
      interval_minutes: 1440,
      max_items_override: resolvedProfile?.max_items ?? null,
      enabled: false,
      last_run_at: null,
      next_run_at: null,
      last_status: null,
      last_job_ids: [],
      last_error: null,
      created_at: now,
      updated_at: now,
    });
  };

  for (const ext of person.external_ids) {
    const prov = ext.provider.trim().toLowerCase();
    if (PREVIEW_NON_DOWNLOADABLE_PROVIDERS.has(prov)) continue;
    const explicitUrl =
      ext.url && /^https?:\/\//i.test(ext.url.trim())
        ? ext.url.trim()
        : /^https?:\/\//i.test(ext.external_id.trim())
          ? ext.external_id.trim()
          : null;

    const platform = PREVIEW_PLATFORM_TEMPLATES[prov];
    if (explicitUrl) {
      registerUrl(explicitUrl, platform?.slug ?? null, platform?.label ?? prov);
      continue;
    }
    if (platform) {
      const handle = ext.external_id.trim().replace(/^@/, '').replace(/^\/+|\/+$/g, '');
      if (/^[A-Za-z0-9._/-]{1,64}$/.test(handle)) {
        registerUrl(platform.toUrl(handle), platform.slug, platform.label);
      }
    }
  }

  for (const rawUrl of extraSourceUrls) {
    if (!rawUrl || !/^https?:\/\//i.test(rawUrl.trim())) continue;
    registerUrl(rawUrl.trim(), null, 'Social Source');
  }

  return created;
}

