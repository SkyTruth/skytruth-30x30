// ? This should be a Collection Type on Strapi, relation with location, which we would then pull from the API
export const LOCATION_TYPES_FILTER_OPTIONS = [
  {
    name: 'Country',
    value: 'country',
  },
  {
    name: 'Worldwide',
    value: 'worldwide',
  },
  {
    name: 'HighSeas',
    value: 'highseas',
  },
  {
    name: 'Region',
    value: 'region',
  },
];

export const CUSTOM_REGION_CODE = 'CREG';

// Remove composite locations so as not to double count areas
export const isExcludedFromCustomRegion = (code: string) => code.endsWith('*') || code === 'MEDI';
