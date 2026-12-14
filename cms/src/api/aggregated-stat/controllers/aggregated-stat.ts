/**
 * Controller logic for fetching statistics aggregated by location
 */
import { FISHING_PROTECTION_LEVEL_STATS_NAMESPACE } from "../../fishing-protection-level-stat/controllers/fishing-protection-level-stat";
import { HABITAT_STATS_NAMESPACE } from "../../habitat-stat/controllers/habitat-stat";
import { MPAA_PROTECTION_LEVEL_STATS_NAMESPACE } from "../../mpaa-protection-level-stat/controllers/mpaa-protection-level-stat";
import { PROTECTION_COVERAGE_STAT_NAMESPACE } from "../../protection-coverage-stat/controllers/protection-coverage-stat";

const AGGREGATED_STATS_NAMESPACE = 'api::aggregated-stat.aggregated-stat';
const LOCATION_NAMESPACE = 'api::location.location';

// Multi-location stats are summed, so the locations can't overlap. Seas overlap EEZs and the
// high seas, and locations with members overlap those members.
const COMBINABLE_LOCATION_TYPES = [['country', 'highseas'], ['sea']];

const getCombinedLocationsError = async (codes: string[]): Promise<string | null> => {
  const locations = await strapi.db.query(LOCATION_NAMESPACE).findMany({
    where: { code: { $in: codes } },
    select: ['code', 'type'],
    populate: { members: { select: ['code'] } },
  });

  const codesWithMembers = locations
    .filter(({ members }) => members?.length)
    .map(({ code }) => code);
  if (codesWithMembers.length) {
    return `Locations made up of other locations can't be combined: ${codesWithMembers.join(', ')}`;
  }

  const types = [...new Set(locations.map(({ type }) => type))];
  const isCombinable = COMBINABLE_LOCATION_TYPES.some((group) =>
    types.every((type) => group.includes(type))
  );
  if (!isCombinable) {
    return `Combined locations must be all countries and high seas, or all seas. Got: ${types.join(', ')}`;
  }

  return null;
};

export enum Stats {
  ProtectionCoverage = 'protection_coverage',
  Habitat = 'habitat',
  MpaaProtectionLevel = 'mpaa_protection_level',
  FishingProtectionLevel = 'fishing_protection_level',
}
export type AggregatedStats = {
  coverage: number,
  protected_area: number,
  locations: string[],
  hasSharedMarineArea: boolean;
  total_area: number,
  updatedAt: string,
  environment?: string,
  fishing_protection_level?: {
    slug: string,
    name: string
  },
  mpaa_protection_level?: {
    slug: string,
    name: string
  },
  habitat?: string,
  year?: number
}
export type StatsResponse = {
  [key in Stats]?: AggregatedStats[]
}

export default {
  async getStats(ctx): Promise<{data: StatsResponse}> {
    try {
      const { query } = ctx;
      const {
        year,
        locations,
        locale='en',
        environment=null,
        stats=Stats.ProtectionCoverage,
        fishing_protection_level=null,
        mpaa_protection_level=null,
        habitat=null
      } = query;

      if (!locations) {
        return ctx.badRequest('locations is not defined');
      }

      const formattedLocs: string[] = locations.toUpperCase().split(',');

      if (formattedLocs.length > 1) {
        const combinedLocationsError = await getCombinedLocationsError(formattedLocs);
        if (combinedLocationsError) {
          return ctx.badRequest(combinedLocationsError);
        }
      }
      const requestedStats: Set<Stats> = new Set(stats.split(','));
      const response = {} as StatsResponse;

      const statsParams = {
        [Stats.ProtectionCoverage]: {
          locations: formattedLocs,
          apiNamespace: PROTECTION_COVERAGE_STAT_NAMESPACE,
          environment, 
          year
        },
        [Stats.Habitat]: {
          locations: formattedLocs,
          locale,
          apiNamespace: HABITAT_STATS_NAMESPACE,
          environment, 
          year,
          subFieldName: 'habitat',
          subFieldValue: habitat,
          // Habitats that existed before is_retired was added have it unset, not false.
          subFieldWhere: {
            $or: [{ is_retired: false }, { is_retired: { $null: true } }],
          },
        },
        [Stats.FishingProtectionLevel]: {
          locations: formattedLocs,
          locale,
          apiNamespace: FISHING_PROTECTION_LEVEL_STATS_NAMESPACE,
          subFieldName: 'fishing_protection_level',
          subFieldValue: fishing_protection_level,
        },
        [Stats.MpaaProtectionLevel]: {
          locations: formattedLocs,
          locale,
          apiNamespace: MPAA_PROTECTION_LEVEL_STATS_NAMESPACE,
          subFieldName: 'mpaa_protection_level',
          subFieldValue: mpaa_protection_level
        },
      }

      const inputValidation = new Set(Object.values(Stats));
      for (const stat of requestedStats) {
        if (inputValidation.has(stat)) {
          response[stat] = await strapi
          .service(AGGREGATED_STATS_NAMESPACE)
          .getAggregatedStats(statsParams[stat])
        }
      }

      return {data: response};
    } catch (error){
      strapi.log.error("Failed to get aggregated stats", error)
      return ctx.badRequest('something bad happened', {error: error.message})
    }
  }
};
