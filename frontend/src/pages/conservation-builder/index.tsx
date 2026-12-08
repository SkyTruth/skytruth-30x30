import { ComponentProps, useEffect } from 'react';

import { QueryClient, dehydrate } from '@tanstack/react-query';
import type { GetServerSideProps } from 'next';

import { PAGES } from '@/constants/pages';
import { useFeatureFlag } from '@/hooks/use-feature-flag';
import MapLayout from '@/layouts/map';
import { fetchTranslations } from '@/lib/i18n';
import mapParamsToSearchParams from '@/lib/mapparams-to-searchparams';
import { getServiceUnavailableProps, isBackendDown } from '@/lib/service-unavailable';
import { CB_API_FLAG, warmCbApi } from '@/lib/utils/fetch-modelling';
import { FCWithMessages } from '@/types';
import { getLocations } from '@/types/generated/location';
import { MapTypes } from '@/types/map';

import { LayoutProps } from '../_app';

const ConservationBuilderPage: FCWithMessages & {
  layout: LayoutProps<Record<string, never>, ComponentProps<typeof MapLayout>>;
} = () => {
  // TODO: TECH-3876, clean up the use_cb_api feature flag
  const isCbApiActive = Boolean(useFeatureFlag(CB_API_FLAG));

  useEffect(() => {
    if (isCbApiActive) warmCbApi();
  }, [isCbApiActive]);

  return null;
};

ConservationBuilderPage.layout = {
  Component: MapLayout,
  props: {
    type: MapTypes.ConservationBuilder,
  },
};

ConservationBuilderPage.messages = ['pages.conservation-builder', ...MapLayout.messages];

export const getServerSideProps: GetServerSideProps = async (context) => {
  const { query } = context;
  const { mapParams = null, 'run-as-of': runAsOf } = query;

  if (mapParams) {
    let searchParams = mapParamsToSearchParams(mapParams);
    if (runAsOf) {
      searchParams += `&run-as-of=${runAsOf}`;
    }

    const target = `/${context.locale}${PAGES.conservationBuilder}/?${searchParams}`;

    return {
      redirect: {
        permanent: false,
        destination: target,
      },
    };
  }

  try {
    await getLocations({ filters: { code: 'GLOB' }, 'pagination[limit]': 1 });
  } catch (error) {
    if (isBackendDown(error)) return getServiceUnavailableProps(context);
  }

  const queryClient = new QueryClient();

  return {
    props: {
      dehydratedState: dehydrate(queryClient),
      messages: await fetchTranslations(context.locale, ConservationBuilderPage.messages),
    },
  };
};

export default ConservationBuilderPage;
