import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../services/api/client";

export const PAGE_SIZE = 20;
/** URL parameters that belong to the page (a tab, the board or list view), not to the list filters. */
export const PAGE_STATE_PARAMS = ["view", "tab"];
const NOT_FILTERS = new Set(["page", "search", ...PAGE_STATE_PARAMS]);

/** The filters named in a URL. A key with an empty value means "this filter was cleared on purpose". */
export function filtersFromParams(searchParams) {
  const out = {};
  searchParams.forEach((value, key) => { if (!NOT_FILTERS.has(key)) out[key] = value; });
  return out;
}

const clean = (filters) => Object.fromEntries(Object.entries(filters).filter(([, v]) => v !== "" && v != null));

/**
 * A paginated, filtered list. With { urlState: true } the URL holds the filters (?status=active&branch=…):
 * a dashboard card links straight to a filtered list, a reload keeps the filters, and changing a filter
 * updates the address. A URL that names any filter replaces the page's default filters.
 */
export function usePaginatedList(endpoint, initialFilters = {}, { urlState = false } = {}) {
  const [searchParams, setSearchParams] = useSearchParams();
  const [localFilters, setLocalFilters] = useState(initialFilters);
  const urlFilters = urlState ? filtersFromParams(searchParams) : null;
  const filters = urlFilters && Object.keys(urlFilters).length ? urlFilters : localFilters;

  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const filterKey = JSON.stringify(clean(filters));
  // The page belongs to one set of filters and one search: when either changes, the list starts at page 1
  // in the same render (no request for a page that may not exist any more).
  const [paging, setPaging] = useState({ key: "", page: 1 });
  const pageKey = `${filterKey}|${search}`;
  const page = paging.key === pageKey ? paging.page : 1;
  const setPage = (n) => setPaging({ key: pageKey, page: n });

  useEffect(() => {                                   // wait 300 ms after typing stops
    const t = setTimeout(() => setSearch(searchInput.trim()), 300);
    return () => clearTimeout(t);
  }, [searchInput]);

  const params = useMemo(() => {
    const p = { page };
    if (search) p.search = search;
    return { ...p, ...JSON.parse(filterKey) };
  }, [page, search, filterKey]);

  const query = useQuery({
    queryKey: [endpoint, params],
    queryFn: async () => unwrap(await api.get(endpoint, { params })),
    placeholderData: keepPreviousData,
  });

  const setFilter = (key, value) => {
    const next = { ...filters, [key]: value ?? "" };
    if (!urlState) { setLocalFilters(next); return; }
    setSearchParams((sp) => {
      const out = new URLSearchParams();
      PAGE_STATE_PARAMS.forEach((k) => { if (sp.get(k)) out.set(k, sp.get(k)); });
      Object.entries(next).forEach(([k, v]) => out.set(k, v));
      return out;
    }, { replace: true });
  };

  return {
    rows: query.data?.results ?? [], count: query.data?.count ?? 0, totals: query.data?.totals ?? null,
    page, setPage, pageSize: PAGE_SIZE,
    searchInput, setSearchInput, filters, setFilter, activeFilters: JSON.parse(filterKey),
    isLoading: query.isLoading, isFetching: query.isFetching, error: query.error, refetch: query.refetch,
  };
}
