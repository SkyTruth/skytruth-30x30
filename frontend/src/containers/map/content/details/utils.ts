import { Location } from '@/types/generated/strapi.schemas';

// Type used to choose the insights table: locations made of members, like sovereigns
// (ARG* for Argentina and Territories) and grouped seas (MEDI), are shown like regions
// with one row per member location
export const getTableLocationType = (location?: Location) => {
  const isSovereign = location?.type === 'country' && location?.code?.endsWith('*');
  const isSeaGroup = location?.type === 'sea' && !!location?.members?.length;

  return isSovereign || isSeaGroup ? 'region' : location?.type;
};
