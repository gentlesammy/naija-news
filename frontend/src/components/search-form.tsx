import type { components } from "@/lib/api/schema";
import type { SearchValues } from "@/lib/news/search-state";
import { PublisherPicker } from "./publisher-picker";
export function SearchForm({
  values,
  categories,
  retryAfterSeconds,
}: {
  values: SearchValues;
  categories: readonly components["schemas"]["Category"][];
  retryAfterSeconds?: number;
}) {
  return (
    <form
      action="/search"
      method="get"
      className="search-form"
      aria-label="Search news"
    >
      <div className="search-query-field">
        <label htmlFor="search-query">Search headlines</label>
        <input
          id="search-query"
          name="q"
          type="search"
          required
          defaultValue={values.q}
          aria-describedby="search-query-help"
        />
        <p id="search-query-help" className="field-hint">
          Use 2 to 200 characters. Quotes match phrases; -word excludes a term.
        </p>
      </div>
      <div>
        <label htmlFor="search-category">Category (optional)</label>
        <select
          id="search-category"
          name="category"
          defaultValue={values.category ?? ""}
        >
          <option value="">All categories</option>
          {values.category &&
            !categories.some((item) => item.slug === values.category) && (
              <option value={values.category}>{values.category}</option>
            )}
          {categories.map((item) => (
            <option key={item.id} value={item.slug}>
              {item.name}
            </option>
          ))}
        </select>
      </div>
      <PublisherPicker
        initialPublisher={values.publisher}
        retryAfterSeconds={retryAfterSeconds}
      />
      <button type="submit" className="search-submit">
        Search
      </button>
    </form>
  );
}
