import axios from 'axios';
import type { Feature } from 'geojson';

import {
  fromCbApiHabitatsData,
  type CbApiHabitatsData,
  type ModellingData,
} from '@/types/modelling';

export const getModellingQueryKey = (tab: string, layerId: string) => ['modelling', tab, layerId];

const getCbApiUrl = (endpoint: string) =>
  `${process.env.NEXT_PUBLIC_CB_API_URL.replace(/\/+$/, '')}/${endpoint}`;

export const warmCbApi = () => {
  axios.get(getCbApiUrl('health')).catch(() => {});
};

export const fetchModelling = (tab: string, feature: Feature) =>
  axios.post<ModellingData>(getCbApiUrl('coverage'), { environment: tab, geometry: feature });

const STAT_CONVERSIONS = {
  'protection-level': (data: ModellingData) => data,
  habitats: (data: CbApiHabitatsData) => fromCbApiHabitatsData(data),
};

export type ModellingStatEndpoint = keyof typeof STAT_CONVERSIONS;

export type ModellingStatData<E extends ModellingStatEndpoint> = ReturnType<
  (typeof STAT_CONVERSIONS)[E]
>;

export const fetchModellingStat = async <E extends ModellingStatEndpoint>(
  endpoint: E,
  feature: Feature,
  params: Record<string, string>
) => {
  const response = await axios.post(getCbApiUrl(endpoint), { ...params, geometry: feature });
  return {
    ...response,
    data: STAT_CONVERSIONS[endpoint](response.data) as ModellingStatData<E>,
  };
};
