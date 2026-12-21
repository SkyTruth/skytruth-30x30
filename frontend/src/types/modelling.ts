export type ModellingLocationArea = {
  code: string;
  // Area of the drawn shape in this location that is not yet protected, in km²
  added_area: number;
};

export type ModellingData = {
  locations: ModellingLocationArea[];
  // Area of the drawn shape, in km²
  total_area: number;
};

export type CbApiHabitatsData = {
  locations: {
    code: string;
    habitats: {
      habitat: string;
      // Area of this habitat in the drawn shape and location that is not yet protected, in km²
      added_area: number;
    }[];
  }[];
  // Area of the drawn shape, in km²
  total_area: number;
};

export const fromCbApiHabitatsData = (data: CbApiHabitatsData): Record<string, ModellingData> => {
  const byHabitat: Record<string, ModellingData> = {};
  data.locations.forEach(({ code, habitats }) =>
    habitats.forEach(({ habitat, added_area }) => {
      byHabitat[habitat] ??= { locations: [], total_area: data.total_area };
      byHabitat[habitat].locations.push({ code, added_area });
    })
  );

  return byHabitat;
};
