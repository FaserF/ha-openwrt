/**
 * @faserf/ha-ui Hierarchical File Explorer primitive (v6.2).
 * Harvested from ha-rclone-backup Drive explorer with solid surfaces, fmtBytes, and 44px touch targets.
 */
import { css, html, nothing, type TemplateResult } from "lit";
import { fmtBytes, fmtRelative } from "@faserf/ui-core";
import { renderSearchFilterBar, renderSegmentedControl, renderDataTableOrCards } from "./controls";
import { renderEmptyState, renderStatusPill } from "./primitives";

export interface ExplorerItem {
  name: string;
  path?: string;
  is_dir?: boolean;
  size?: number;
  modified?: string;
  mime?: string;
}

export interface FileExplorerOptions {
  items: ReadonlyArray<ExplorerItem>;
  inTrash?: boolean;
  currentPath: string;
  viewMode: "grid" | "list";
  query: string;
  busy?: boolean;
  rootLabel?: string;
  onViewMode: (mode: "grid" | "list") => void;
  onQuery: (query: string) => void;
  onNavigate: (path: string) => void;
  onOpenItem: (item: ExplorerItem) => void;
  onDelete?: (item: ExplorerItem) => void;
  onRestore?: (item: ExplorerItem) => void;
  onNewFolder?: () => void;
  onUpload?: (files: FileList) => void;
  onEmptyTrash?: () => void;
}

export const haFileExplorerStyles = css`
  .ha-fe-bar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
    padding: 12px 14px;
    border-radius: var(--faserf-radius-md, 14px);
    background: var(--faserf-surface);
    border: 1px solid var(--faserf-border);
    margin-bottom: 12px;
  }
  .ha-fe-crumbs {
    display: flex;
    align-items: center;
    gap: 6px;
    flex-wrap: wrap;
    font-size: var(--faserf-text-sm, 0.875rem);
  }
  .ha-fe-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(192px, 1fr));
    gap: 10px;
  }
  .ha-fe-tile {
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 10px;
    padding: 14px;
    border-radius: var(--faserf-radius-md, 14px);
    background: var(--faserf-surface);
    border: 1px solid var(--faserf-border);
    transition: border-color var(--faserf-duration-fast, 160ms) ease;
  }
  .ha-fe-tile:hover {
    border-color: var(--faserf-accent);
  }
  .ha-fe-btn {
    min-height: var(--faserf-tap-min, 44px);
    padding: 6px 12px;
    border-radius: var(--faserf-radius-sm, 10px);
    border: 1px solid var(--faserf-border);
    background: var(--faserf-surface-2);
    color: var(--faserf-text);
    font: inherit;
    font-size: var(--faserf-text-xs, 0.78rem);
    font-weight: 600;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .ha-fe-btn.primary {
    background: var(--faserf-accent);
    color: var(--faserf-on-accent);
    border-color: transparent;
  }
`;

export function renderFileExplorer(opts: FileExplorerOptions): TemplateResult {
  const q = opts.query.trim().toLowerCase();
  const filtered = opts.items.filter((i) => !q || i.name.toLowerCase().includes(q));
  const parts = opts.currentPath.split("/").filter(Boolean);
  const inTrash = Boolean(opts.inTrash);
  const busy = Boolean(opts.busy);

  return html`
    <div class="ha-tab-enter">
      <div class="ha-fe-bar">
        ${!inTrash
          ? html`
              <div class="ha-fe-crumbs" role="navigation" aria-label="Breadcrumb">
                <button
                  type="button"
                  class="ha-chip ${opts.currentPath === "/" ? "active" : ""}"
                  @click=${() => opts.onNavigate("/")}
                >
                  ${opts.rootLabel ?? "Root"}
                </button>
                ${parts.map((seg, idx) => {
                  const target = "/" + parts.slice(0, idx + 1).join("/");
                  return html`
                    <span style="color:var(--faserf-text-muted)">/</span>
                    <button
                      type="button"
                      class="ha-chip ${idx === parts.length - 1 ? "active" : ""}"
                      @click=${() => opts.onNavigate(target)}
                    >
                      ${seg}
                    </button>
                  `;
                })}
              </div>
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                ${opts.onNewFolder
                  ? html`<button type="button" class="ha-fe-btn" ?disabled=${busy} @click=${opts.onNewFolder}>+ Folder</button>`
                  : nothing}
                ${opts.onUpload
                  ? html`
                      <label class="ha-fe-btn primary" style="cursor:pointer;">
                        Upload
                        <input
                          type="file"
                          multiple
                          hidden
                          @change=${(e: Event) => {
                            const files = (e.target as HTMLInputElement).files;
                            if (files?.length) opts.onUpload?.(files);
                          }}
                        />
                      </label>
                    `
                  : nothing}
              </div>
            `
          : html`
              <div>
                <div style="font-size:var(--faserf-text-xs,0.75rem);color:var(--faserf-text-muted);text-transform:uppercase;font-weight:700;">Trash</div>
                <strong>${filtered.length} item(s)</strong>
              </div>
              ${opts.onEmptyTrash && filtered.length
                ? html`<button type="button" class="ha-fe-btn" ?disabled=${busy} @click=${opts.onEmptyTrash}>Empty Trash</button>`
                : nothing}
            `}
      </div>

      ${renderSearchFilterBar({
        query: opts.query,
        placeholder: inTrash ? "Filter trash..." : "Filter files & folders...",
        onQueryChange: opts.onQuery,
        countLabel: `${filtered.length} items`,
        rightSlot: renderSegmentedControl(
          [
            { id: "grid", label: "Grid" },
            { id: "list", label: "List" },
          ],
          opts.viewMode,
          opts.onViewMode,
          "View mode",
        ),
      })}

      ${filtered.length === 0
        ? renderEmptyState({
            title: inTrash ? "Trash is Empty" : "Folder is Empty",
            subtitle: inTrash
              ? "Deleted files appear here for recovery."
              : "Upload files or create a folder to get started.",
          })
        : opts.viewMode === "grid"
          ? html`
              <div class="ha-fe-grid">
                ${filtered.map(
                  (item) => html`
                    <div class="ha-fe-tile">
                      <button
                        type="button"
                        style="border:none;background:none;color:inherit;text-align:left;cursor:pointer;padding:0;"
                        @click=${() => opts.onOpenItem(item)}
                      >
                        <div style="font-size:1.35rem;margin-bottom:6px;" aria-hidden="true">${item.is_dir ? "📁" : "📄"}</div>
                        <strong style="font-size:var(--faserf-text-sm,0.875rem);word-break:break-word;">${item.name}</strong>
                        <div class="faserf-num" style="font-size:var(--faserf-text-xs,0.75rem);color:var(--faserf-text-muted);margin-top:3px;">
                          ${item.is_dir ? "Folder" : fmtBytes(item.size)}
                          ${item.modified ? html` · ${fmtRelative(item.modified)}` : nothing}
                        </div>
                      </button>
                      <div style="display:flex;gap:6px;justify-content:flex-end;">
                        ${inTrash && opts.onRestore
                          ? html`<button type="button" class="ha-fe-btn" @click=${() => opts.onRestore?.(item)}>Restore</button>`
                          : nothing}
                        ${opts.onDelete
                          ? html`<button type="button" class="ha-fe-btn" @click=${() => opts.onDelete?.(item)}>${inTrash ? "Purge" : "Delete"}</button>`
                          : nothing}
                      </div>
                    </div>
                  `,
                )}
              </div>
            `
          : html`
              <div style="padding:12px;border-radius:var(--faserf-radius-md,14px);background:var(--faserf-surface);border:1px solid var(--faserf-border);">
                ${renderDataTableOrCards(
                  filtered,
                  [
                    {
                      key: "name",
                      label: "Name",
                      render: (i) => html`
                        <button type="button" style="border:none;background:none;color:inherit;font:inherit;font-weight:600;cursor:pointer;padding:0;min-height:var(--faserf-tap-min,44px);display:inline-flex;align-items:center;gap:6px;" @click=${() => opts.onOpenItem(i)}>
                          <span aria-hidden="true">${i.is_dir ? "📁" : "📄"}</span>${i.name}
                        </button>
                      `,
                    },
                    {
                      key: "type",
                      label: "Type",
                      render: (i) => renderStatusPill(i.is_dir ? "Folder" : "File", i.is_dir ? "accent" : "neutral"),
                    },
                    {
                      key: "size",
                      label: "Size",
                      render: (i) => html`<span class="faserf-num">${i.is_dir ? "—" : fmtBytes(i.size)}</span>`,
                    },
                    {
                      key: "modified",
                      label: "Modified",
                      render: (i) => (i.modified ? fmtRelative(i.modified) : "—"),
                    },
                    {
                      key: "act",
                      label: "Actions",
                      render: (i) => html`
                        <div style="display:flex;gap:6px;flex-wrap:wrap;">
                          ${inTrash && opts.onRestore
                            ? html`<button type="button" class="ha-fe-btn" @click=${() => opts.onRestore?.(i)}>Restore</button>`
                            : nothing}
                          ${opts.onDelete
                            ? html`<button type="button" class="ha-fe-btn" @click=${() => opts.onDelete?.(i)}>${inTrash ? "Purge" : "Delete"}</button>`
                            : nothing}
                        </div>
                      `,
                    },
                  ],
                  (i) => html`
                    <div class="ha-mobile-card" style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                      <button type="button" style="border:none;background:none;color:inherit;font:inherit;font-weight:600;text-align:left;cursor:pointer;padding:0;min-height:var(--faserf-tap-min,44px);" @click=${() => opts.onOpenItem(i)}>
                        <span aria-hidden="true">${i.is_dir ? "📁" : "📄"}</span> ${i.name}
                        <div class="faserf-num" style="font-size:var(--faserf-text-xs,0.75rem);color:var(--faserf-text-muted);font-weight:400;">
                          ${i.is_dir ? "Folder" : fmtBytes(i.size)}${i.modified ? ` · ${fmtRelative(i.modified)}` : ""}
                        </div>
                      </button>
                      <div style="display:flex;gap:6px;">
                        ${inTrash && opts.onRestore
                          ? html`<button type="button" class="ha-fe-btn" @click=${() => opts.onRestore?.(i)}>Restore</button>`
                          : nothing}
                        ${opts.onDelete
                          ? html`<button type="button" class="ha-fe-btn" @click=${() => opts.onDelete?.(i)}>${inTrash ? "Purge" : "Delete"}</button>`
                          : nothing}
                      </div>
                    </div>
                  `,
                )}
              </div>
            `}
    </div>
  `;
}
