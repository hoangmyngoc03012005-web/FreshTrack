const ROUTE_COLORS = ["#0d9488", "#d97706", "#4f46e5", "#e11d48", "#0284c7", "#65a30d", "#9333ea", "#c2410c"];

export const routeColor = (index: number) => ROUTE_COLORS[index % ROUTE_COLORS.length];
