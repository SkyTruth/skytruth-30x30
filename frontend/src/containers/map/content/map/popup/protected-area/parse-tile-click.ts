import type { Feature } from 'geojson';

export type ClickedPa = {
  wdpaid?: string;
  wdpaPId?: string;
  zoneId?: string;
  // Tile fields, used when an MPAtlas zone has no `/pas` row (not yet established).
  name?: string;
  protectionLevelSlug?: string;
  establishmentStageSlug?: string;
  designation?: string;
  year?: string | number;
  locationCode?: string;
};

// The pipeline writes missing ids as the strings pandas prints for nulls, in
// both the tiles and the database; none of them may ever reach a query.
const MISSING_IDS = new Set(['', 'None', 'nan', 'NaN', '<NA>', 'null']);

export const normalizeId = (value: unknown) =>
  value == null || MISSING_IDS.has(String(value)) ? undefined : String(value);

// MPAtlas still reports pre-WDPCA parcel ids (`2628_E`); the WDPCA renumbered
// parcels by alphabet position (`2628_5`). Remove once MPAtlas catches up.
const LETTER_PARCEL_ID = /^(\d+)_([A-Z])$/;
const NUMBER_PARCEL_ID = /^(\d+)_([1-9]|1\d|2[0-6])$/;

export const normalizeParcelId = (value: unknown) => {
  const id = normalizeId(value);
  const match = id?.match(LETTER_PARCEL_ID);
  return match ? `${match[1]}_${match[2].charCodeAt(0) - 64}` : id;
};

export const letterParcelId = (id: string) => {
  const match = id.match(NUMBER_PARCEL_ID);
  return match ? `${match[1]}_${String.fromCharCode(64 + Number(match[2]))}` : undefined;
};

// The WDPCA folded some zoned sites into one unsuffixed record (`1850`), so a
// converted MPAtlas id (`1850_1`) can name a parcel Protected Planet no longer has.
export const resolveParcelId = (
  { wdpaPId, wdpaid }: Pick<ClickedPa, 'wdpaPId' | 'wdpaid'>,
  protectedPlanetParcelIds: Set<string>
) =>
  wdpaPId &&
  wdpaid &&
  !protectedPlanetParcelIds.has(wdpaPId) &&
  protectedPlanetParcelIds.has(wdpaid)
    ? wdpaid
    : wdpaPId;

// The pipeline's conversion of MPAtlas's raw establishment stage to the DB slug.
const ESTABLISHMENT_STAGE_SLUGS: Record<string, string> = {
  'actively managed': 'actively-managed',
  designated: 'designated',
  implemented: 'implemented',
  unknown: 'unknown',
  'proposed/committed': 'proposed-committed',
};

// The WDPA and MPAtlas tilesets spell the same ids differently.
export const readClickedPa = (properties: Feature['properties']): ClickedPa => ({
  wdpaid: normalizeId(properties.WDPAID ?? properties.wdpa_id),
  wdpaPId: normalizeParcelId(properties.WDPA_PID ?? properties.wdpa_pid),
  zoneId: normalizeId(properties.zone_id),
  name: properties.name ?? properties.NAME,
  protectionLevelSlug: properties.protection,
  establishmentStageSlug: ESTABLISHMENT_STAGE_SLUGS[properties.establishm] ?? properties.establishm,
  designation: properties.designatio,
  year: properties.year,
  locationCode: properties.location_i,
});

export const clickedPaKey = (pa: ClickedPa) => {
  const key = [pa.wdpaPId, pa.wdpaid, pa.zoneId].join('|');
  return key === '||' ? undefined : key;
};

type CardIds = Pick<ClickedPa, 'wdpaid' | 'wdpaPId' | 'zoneId'>;

export const paKeyOf = ({ wdpaPId, wdpaid }: CardIds) => wdpaPId ?? wdpaid;

export const cardKey = (ids: CardIds) => {
  const paKey = paKeyOf(ids);
  if (paKey && ids.zoneId) return `${paKey}|zone-${ids.zoneId}`;
  return paKey ?? (ids.zoneId ? `zone-${ids.zoneId}` : undefined);
};

// One card per clicked zone; a parcel only gets its own card when none of its
// zones was clicked, or it has no zones.
export const clickedCards = <T>(items: T[], keyOf: (item: T) => string | undefined) => {
  const cards = new Map<string, T>();
  items.forEach((item) => {
    const key = keyOf(item);
    if (key && !cards.has(key)) cards.set(key, item);
  });

  const keys = [...cards.keys()];
  keys.forEach((key) => {
    if (keys.some((other) => other.startsWith(`${key}|zone-`))) cards.delete(key);
  });

  return cards;
};

// MPAtlas's raw `country` field is a delimited list of ISO3 codes; mirror the
// pipeline, which splits it and maps Antarctica to the high seas and Åland to Finland.
export const readTileLocations = (raw: string | undefined) =>
  (raw ?? '')
    .split(/[;:,]/)
    .map((code) => code.trim())
    .filter(Boolean)
    .map((code) => {
      if (code === 'ATA') return { code: 'ABNJ', type: 'highseas' };
      if (code === 'ALA') return { code: 'FIN', type: 'country' };
      return { code, type: 'country' };
    });
