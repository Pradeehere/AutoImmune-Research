export type NavTab = 'overview' | 'explorer' | 'inspector' | 'results' | 'risk-estimation' | 'validation-cost';
export type OperationsView = 'overview' | 'projects' | 'incidents' | 'jobs' | 'patches' | 'approvals' | 'releases' | 'events' | 'audit';
export const OPERATIONS_VIEWS: OperationsView[] = ['overview', 'projects', 'incidents', 'jobs', 'patches', 'approvals', 'releases', 'events', 'audit'];

export type Route =
  | { page: 'landing' }
  | { page: 'console'; tab: NavTab }
  | { page: 'operations'; view: OperationsView; id: string | null }
  | { page: 'missing' };

/** The last names of earlier console addresses keep working. */
const TABS: Record<string, NavTab> = {
  '': 'overview', overview: 'overview', explorer: 'explorer', pipeline: 'explorer', inspector: 'inspector', patches: 'inspector',
  results: 'results', research: 'results', 'risk-estimation': 'risk-estimation', 'validation-cost': 'validation-cost',
};
/** Views whose items have a page of their own. */
const WITH_DETAIL: OperationsView[] = ['jobs', 'patches', 'releases'];

export function matchRoute(path: string): Route {
  const [first = '', second = '', third, ...rest] = path.split('/').slice(1).map((part) => part.toLowerCase());
  if (path === '/' || path === '') return { page: 'landing' };
  if (first === 'console' && third === undefined && Object.hasOwn(TABS, second)) return { page: 'console', tab: TABS[second] };
  if (first === 'operations' && rest.length === 0) {
    const view = (second || 'overview') as OperationsView;
    if (OPERATIONS_VIEWS.includes(view) && (third === undefined || (third !== '' && WITH_DETAIL.includes(view)))) {
      return { page: 'operations', view, id: third ?? null };
    }
  }
  return { page: 'missing' };
}

export const consolePath = (tab: NavTab) => (tab === 'overview' ? '/console' : `/console/${tab}`);
/** The names of the operations views, for the navigation and the title of the browser tab. */
export const OPERATIONS_LABEL: Record<OperationsView, string> = {
  overview: 'Overview', projects: 'Projects', incidents: 'Incidents', jobs: 'Jobs', patches: 'Patches', approvals: 'Approvals', releases: 'Releases',
  events: 'Live events', audit: 'Audit history',
};
const ITEM: Partial<Record<OperationsView, string>> = { jobs: 'Job', patches: 'Patch', releases: 'Release' };
export const operationsTitle = (view: OperationsView, id: string | null) => (id ? `${ITEM[view]} ${id.slice(0, 8)}` : OPERATIONS_LABEL[view]);
export const operationsPath = (view: OperationsView, id?: string) =>
  `/operations${view === 'overview' ? '' : `/${view}`}${id ? `/${encodeURIComponent(id)}` : ''}`;
