export interface ScrollChromeOptions {
  hideThresholdPx?: number;
  showThresholdPx?: number;
  minScrollToHidePx?: number;
  container?: HTMLElement | null;
}

/**
 * Scroll-aware PWA chrome controller for Lit panels.
 * Sets `data-scroll-hidden` and `data-scroll-compact` on the host element:
 * - Scrolling down > hideThresholdPx (and past minScrollToHidePx) hides the mobile bottom dock & compacts the topbar.
 * - Scrolling up > showThresholdPx, reaching top/bottom, or calling `reveal()` restores full chrome smoothly.
 */
export class ScrollChromeController {
  private readonly _host: HTMLElement;
  private readonly _hideDelta: number;
  private readonly _showDelta: number;
  private readonly _minScroll: number;
  private _container: HTMLElement | null;
  private _lastY = 0;
  private _raf = 0;
  private _hidden = false;
  private _compact = false;
  private readonly _onScrollBound = () => this._schedule();

  constructor(host: HTMLElement, options: ScrollChromeOptions = {}) {
    this._host = host;
    this._hideDelta = options.hideThresholdPx ?? 24;
    this._showDelta = options.showThresholdPx ?? 10;
    this._minScroll = options.minScrollToHidePx ?? 48;
    this._container = options.container ?? null;
  }

  attach(container?: HTMLElement | null): void {
    this.detach();
    if (container !== undefined) this._container = container;
    this._lastY = this._readY();
    globalThis.window?.addEventListener("scroll", this._onScrollBound, { passive: true });
    this._container?.addEventListener("scroll", this._onScrollBound, { passive: true });
  }

  detach(): void {
    if (this._raf) {
      globalThis.cancelAnimationFrame?.(this._raf);
      this._raf = 0;
    }
    globalThis.window?.removeEventListener("scroll", this._onScrollBound);
    this._container?.removeEventListener("scroll", this._onScrollBound);
  }

  reveal(): void {
    this._setHidden(false);
    this._setCompact(this._readY() > 24);
  }

  private _readY(): number {
    if (this._container && this._container.scrollHeight > this._container.clientHeight + 4) {
      return this._container.scrollTop;
    }
    return globalThis.window?.scrollY ?? globalThis.document?.documentElement?.scrollTop ?? 0;
  }

  private _isNearBottom(): boolean {
    if (this._container && this._container.scrollHeight > this._container.clientHeight + 4) {
      return this._container.scrollHeight - this._container.scrollTop - this._container.clientHeight <= 32;
    }
    const doc = globalThis.document?.documentElement;
    if (!doc) return false;
    return doc.scrollHeight - (globalThis.window?.scrollY ?? 0) - (globalThis.window?.innerHeight ?? 0) <= 32;
  }

  private _schedule(): void {
    if (this._raf) return;
    this._raf = globalThis.requestAnimationFrame?.(() => {
      this._raf = 0;
      this._update();
    }) ?? 0;
  }

  private _update(): void {
    const y = this._readY();
    const delta = y - this._lastY;
    this._setCompact(y > 28);
    if (y <= 24 || this._isNearBottom()) {
      this._setHidden(false);
      this._lastY = y;
      return;
    }
    if (delta > this._hideDelta && y > this._minScroll) {
      this._setHidden(true);
      this._lastY = y;
    } else if (delta < -this._showDelta) {
      this._setHidden(false);
      this._lastY = y;
    }
  }

  private _setHidden(next: boolean): void {
    if (this._hidden === next) return;
    this._hidden = next;
    if (next) this._host.setAttribute("data-scroll-hidden", "");
    else this._host.removeAttribute("data-scroll-hidden");
  }

  private _setCompact(next: boolean): void {
    if (this._compact === next) return;
    this._compact = next;
    if (next) this._host.setAttribute("data-scroll-compact", "");
    else this._host.removeAttribute("data-scroll-compact");
  }
}
