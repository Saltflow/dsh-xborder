/**
 * kline-board — Client half of the daily-K candlestick board.
 *
 * Registers a sidebar panel icon and its full-page panel, then draws one
 * candlestick chart per monitored symbol from the Host route `/kline-board/board`.
 * Plain JS with no build step: React comes from the module table.
 */
window.__ModuleLoader__.load({
  id: '@local/kline-board',
  factory(require) {
    const React = require('react')
    const h = React.createElement
    const { useState, useEffect, useMemo, useRef, useCallback } = React

    const MODULE_NAME = 'kline-board-client'
    const PANEL_ID = 'kline-board'
    const BOARD_PATH = '/kline-board/board'
    const REFRESH_PATH = '/kline-board/refresh'
    const RANGE_OPTIONS = [30, 60, 120, 250]
    const DEFAULT_RANGE = 120
    const POLL_INTERVAL_MS = 1500
    const POLL_MAX_ROUNDS = 1200

    const UP_COLOR = '#e05850'
    const DOWN_COLOR = '#22a06b'
    const FLAT_COLOR = '#8a8f99'

    // Chart box: price pane, volume pane, then the date strip.
    const PAD_TOP = 8
    const PAD_LEFT = 4
    const PAD_RIGHT = 50
    const PRICE_H = 156
    const GAP = 8
    const VOL_H = 40
    const DATE_H = 14
    const CHART_H = PAD_TOP + PRICE_H + GAP + VOL_H + DATE_H

    // -----------------------------------------------------------------------
    // Text
    // -----------------------------------------------------------------------

    const DICT = {
      zh: {
        navLabel: '日K看板',
        title: '日K蜡烛图看板',
        subtitle: '监控标的取自 config/config.yaml，K线取自项目数据接口的本地缓存',
        range: '区间',
        rangeDays: '近{n}日',
        ma: '均线',
        refresh: '重新抓取',
        refreshing: '抓取中',
        loading: '正在读取本地K线缓存…',
        retry: '重试',
        unknownError: '未知错误',
        loadFailed: '加载失败：{reason}',
        routeMissing: '看板数据接口未就绪，插件可能尚未启用或 Host 半未加载。',
        count: '{n} 只标的',
        dataDate: '各缓存中最晚日期 {date}',
        noDataDate: '暂无交易日',
        staleDays: '滞后 {n} 天',
        upToDate: '当日缓存',
        source: '缓存目录',
        maxBars: '每图 {n} 根',
        noCache: '本地无K线缓存',
        noCacheHint: '点「重新抓取」，用项目数据接口拉一次日线。',
        emptyCache: '缓存为空',
        readFailed: '读取缓存失败',
        stopped: '刷新失败，暂停展示。缓存截至 {date}',
        waiting: '刷新中，暂停展示',
        unknownDate: '未知',
        zeroSymbols: 'config/config.yaml 里没有配置监控标的。',
        open: '开',
        high: '高',
        low: '低',
        close: '收',
        volume: '量',
        change: '涨跌',
        bars: '{n} 根',
        jobRunning: '抓取中 {done}/{total} · {current}',
        jobRunningNoCurrent: '抓取中 {done}/{total}',
        jobDone: '抓取完成：{message}',
        jobError: '抓取失败：{message}',
        jobIdle: '缓存未刷新',
        disabled: '本面板未开启抓取',
        limitReached: '标的数量已达上限',
      },
      en: {
        navLabel: 'Daily K',
        title: 'Daily Candlestick Board',
        subtitle: 'Symbols come from config/config.yaml; candles come from the local data cache',
        range: 'Range',
        rangeDays: '{n}d',
        ma: 'MA',
        refresh: 'Refetch',
        refreshing: 'Refetching',
        loading: 'Reading the local K-line cache…',
        retry: 'Retry',
        unknownError: 'unknown error',
        loadFailed: 'Failed to load: {reason}',
        routeMissing: 'The board route is not ready; the plugin may be disabled or its Host half did not load.',
        count: '{n} symbols',
        dataDate: 'newest cache date {date}',
        noDataDate: 'no session yet',
        staleDays: '{n}d behind',
        upToDate: 'cached today',
        source: 'Cache',
        maxBars: '{n} bars per chart',
        noCache: 'No cached K-line',
        noCacheHint: 'Press “Refetch” to pull daily data through the project data interface.',
        emptyCache: 'Cache is empty',
        readFailed: 'Failed to read the cache',
        stopped: 'Refresh failed. Chart withheld. Cache as of {date}',
        waiting: 'Refreshing. Chart withheld.',
        unknownDate: 'unknown',
        zeroSymbols: 'config/config.yaml lists no monitored symbol.',
        open: 'O',
        high: 'H',
        low: 'L',
        close: 'C',
        volume: 'V',
        change: 'Chg',
        bars: '{n} bars',
        jobRunning: 'Refetching {done}/{total} · {current}',
        jobRunningNoCurrent: 'Refetching {done}/{total}',
        jobDone: 'Done: {message}',
        jobError: 'Failed: {message}',
        jobIdle: 'Cache not refreshed',
        disabled: 'Refetching is disabled for this panel',
        limitReached: 'symbol limit reached',
      },
    }

    function translate(language, key, params) {
      const table = DICT[language] || DICT.zh
      const raw = table[key] ?? DICT.zh[key] ?? key
      if (!params) return raw
      return raw.replace(/\{(\w+)\}/g, (match, name) =>
        params[name] === undefined || params[name] === null ? match : String(params[name]),
      )
    }

    function activeLanguage(locale) {
      try {
        const snapshot = locale?.getSnapshot?.() ?? locale?.getLocale?.()
        const active = String(snapshot?.active || 'zh').toLowerCase()
        return active.startsWith('zh') ? 'zh' : 'en'
      } catch {
        return 'zh'
      }
    }

    function useI18n(locale) {
      const [language, setLanguage] = useState(() => activeLanguage(locale))
      useEffect(() => {
        if (!locale || typeof locale.subscribe !== 'function') return undefined
        const off = locale.subscribe(() => setLanguage(activeLanguage(locale)))
        return off
      }, [locale])
      return useMemo(
        () => (key, params) => translate(language, key, params),
        [language],
      )
    }

    // -----------------------------------------------------------------------
    // Formatting
    // -----------------------------------------------------------------------

    function formatPrice(value) {
      if (!Number.isFinite(value)) return '—'
      const abs = Math.abs(value)
      if (abs >= 100) return value.toFixed(2)
      if (abs >= 10) return value.toFixed(2)
      return value.toFixed(3)
    }

    function formatPercent(value) {
      if (!Number.isFinite(value)) return '—'
      const sign = value > 0 ? '+' : ''
      return `${sign}${value.toFixed(2)}%`
    }

    function formatVolume(value) {
      if (!Number.isFinite(value)) return '—'
      const abs = Math.abs(value)
      if (abs >= 1e8) return `${(value / 1e8).toFixed(2)}亿`
      if (abs >= 1e4) return `${(value / 1e4).toFixed(1)}万`
      return String(Math.round(value))
    }

    function toneOf(value) {
      if (!Number.isFinite(value) || value === 0) return 'flat'
      return value > 0 ? 'up' : 'down'
    }

    function colorOf(tone) {
      if (tone === 'up') return UP_COLOR
      if (tone === 'down') return DOWN_COLOR
      return FLAT_COLOR
    }

    // -----------------------------------------------------------------------
    // Chart geometry
    // -----------------------------------------------------------------------

    function round2(value) {
      return Math.round(value * 100) / 100
    }

    function movingAverages(candles, periods) {
      const lines = {}
      for (const period of periods) {
        const line = new Array(candles.length).fill(null)
        let sum = 0
        for (let index = 0; index < candles.length; index += 1) {
          sum += candles[index][4]
          if (index >= period) sum -= candles[index - period][4]
          if (index >= period - 1) line[index] = sum / period
        }
        lines[`ma${period}`] = line
      }
      return lines
    }

    /**
     * Turn the visible candle slice into ready-to-render SVG path strings.
     */
    function buildGeometry(slice, averages, width, showMA) {
      const count = slice.length
      const plotLeft = PAD_LEFT
      const plotRight = Math.max(plotLeft + 40, width - PAD_RIGHT)
      const plotWidth = plotRight - plotLeft
      const step = plotWidth / Math.max(1, count)
      const xOf = (index) => plotLeft + (index + 0.5) * step

      const priceTop = PAD_TOP
      const priceBottom = PAD_TOP + PRICE_H
      const volumeTop = priceBottom + GAP
      const volumeBottom = volumeTop + VOL_H

      const maLines = showMA
        ? {
            ma5: (averages.ma5 || []).slice(-count),
            ma20: (averages.ma20 || []).slice(-count),
          }
        : null

      let min = Infinity
      let max = -Infinity
      for (const candle of slice) {
        if (candle[3] < min) min = candle[3]
        if (candle[2] > max) max = candle[2]
      }
      if (maLines) {
        for (const key of ['ma5', 'ma20']) {
          for (const value of maLines[key]) {
            if (!Number.isFinite(value)) continue
            if (value < min) min = value
            if (value > max) max = value
          }
        }
      }
      if (!Number.isFinite(min) || !Number.isFinite(max) || max <= min) {
        min = Number.isFinite(min) ? min : 0
        max = min + 1
      }
      const span = max - min
      min -= span * 0.06
      max += span * 0.06
      const priceScale = max - min || 1
      const yOf = (value) => priceBottom - ((value - min) / priceScale) * PRICE_H

      let volumeMax = 0
      for (const candle of slice) if (candle[5] > volumeMax) volumeMax = candle[5]
      if (!(volumeMax > 0)) volumeMax = 1
      const volumeY = (value) =>
        volumeBottom - (Math.max(0, value) / volumeMax) * VOL_H

      const bodyWidth = Math.max(1, Math.min(step * 0.66, 16))
      const half = bodyWidth / 2
      let upBody = ''
      let upWick = ''
      let downBody = ''
      let downWick = ''

      for (let index = 0; index < count; index += 1) {
        const candle = slice[index]
        const x = xOf(index)
        const open = candle[1]
        const high = candle[2]
        const low = candle[3]
        const close = candle[4]
        const rising = close >= open
        const yOpen = yOf(open)
        const yClose = yOf(close)
        const bodyTop = Math.min(yOpen, yClose)
        const bodyHeight = Math.max(1, Math.abs(yClose - yOpen))
        const wick = `M${round2(x)} ${round2(yOf(high))}V${round2(yOf(low))}`
        const body = `M${round2(x - half)} ${round2(bodyTop)}h${round2(bodyWidth)}v${round2(bodyHeight)}h${round2(-bodyWidth)}z`
        if (rising) {
          upWick += wick
          upBody += body
        } else {
          downWick += wick
          downBody += body
        }
      }

      const maPaths = {}
      if (maLines) {
        for (const key of ['ma5', 'ma20']) {
          const values = maLines[key]
          let path = ''
          let started = false
          for (let index = 0; index < values.length; index += 1) {
            const value = values[index]
            if (!Number.isFinite(value)) {
              started = false
              continue
            }
            const x = round2(xOf(index))
            const y = round2(yOf(value))
            path += started ? `L${x} ${y}` : `M${x} ${y}`
            started = true
          }
          maPaths[key] = path
        }
      }

      const gridLines = [0, 0.25, 0.5, 0.75, 1].map((fraction) => {
        const value = min + (max - min) * fraction
        return {
          y: round2(yOf(value)),
          label: formatPrice(value),
        }
      })

      const last = slice[count - 1]
      const lastY = round2(yOf(last[4]))

      const dateIndices = count >= 3 ? [0, Math.floor((count - 1) / 2), count - 1] : [0, count - 1]
      const dateLabels = []
      const seen = new Set()
      for (const index of dateIndices) {
        if (seen.has(index) || !slice[index]) continue
        seen.add(index)
        dateLabels.push({
          x: round2(xOf(index)),
          text: String(slice[index][0]).slice(5),
          anchor: index === 0 ? 'start' : index === count - 1 ? 'end' : 'middle',
        })
      }

      return {
        width,
        plotLeft,
        plotRight,
        step,
        xOf,
        priceTop,
        priceBottom,
        volumeTop,
        volumeBottom,
        bodyWidth,
        upBody,
        upWick,
        downBody,
        downWick,
        maPaths,
        gridLines,
        lastY,
        lastClose: last[4],
        dateLabels,
      }
    }

    // -----------------------------------------------------------------------
    // Width measurement
    // -----------------------------------------------------------------------

    function useElementWidth(ref, fallback) {
      const [width, setWidth] = useState(fallback)
      useEffect(() => {
        const node = ref.current
        if (!node) return undefined
        const measure = () => {
          const next =
            node.clientWidth || node.getBoundingClientRect().width || fallback
          setWidth(Math.max(220, Math.round(next)))
        }
        measure()
        if (typeof ResizeObserver === 'undefined') {
          window.addEventListener('resize', measure)
          return () => window.removeEventListener('resize', measure)
        }
        const observer = new ResizeObserver(measure)
        observer.observe(node)
        return () => observer.disconnect()
      }, [ref, fallback])
      return width
    }

    // -----------------------------------------------------------------------
    // Chart
    // -----------------------------------------------------------------------

    function CandleChart({ geometry, hoverIndex, onHover, language }) {
      const svgRef = useRef(null)

      const handleMove = useCallback(
        (event) => {
          const node = svgRef.current
          if (!node || !geometry || geometry.step <= 0) return
          const box = node.getBoundingClientRect()
          const x = event.clientX - box.left
          const raw = Math.round((x - geometry.plotLeft) / geometry.step - 0.5)
          const index = Math.max(0, Math.min(Math.max(0, geometry.count - 1), raw))
          onHover(index)
        },
        [geometry, onHover],
      )

      const handleLeave = useCallback(() => onHover(-1), [onHover])

      const children = []
      children.push(
        h(
          'g',
          { key: 'grid' },
          geometry.gridLines.map((line, index) =>
            h(
              'g',
              { key: `grid-${index}` },
              h('line', {
                x1: geometry.plotLeft,
                x2: geometry.plotRight,
                y1: line.y,
                y2: line.y,
                stroke: 'currentColor',
                strokeWidth: 1,
                strokeOpacity: 0.08,
              }),
              h(
                'text',
                {
                  x: geometry.plotRight + 6,
                  y: line.y,
                  fontSize: 9,
                  fill: 'currentColor',
                  fillOpacity: 0.55,
                  dominantBaseline: 'middle',
                },
                line.label,
              ),
            ),
          ),
        ),
      )

      children.push(
        h(
          'g',
          { key: 'volume' },
          sliceVolumeBars(geometry),
        ),
      )

      children.push(
        h('path', {
          key: 'up-wick',
          d: geometry.upWick,
          stroke: UP_COLOR,
          strokeWidth: 1,
          fill: 'none',
          shapeRendering: 'crispEdges',
        }),
        h('path', {
          key: 'down-wick',
          d: geometry.downWick,
          stroke: DOWN_COLOR,
          strokeWidth: 1,
          fill: 'none',
          shapeRendering: 'crispEdges',
        }),
        h('path', { key: 'up-body', d: geometry.upBody, fill: UP_COLOR, shapeRendering: 'crispEdges' }),
        h('path', {
          key: 'down-body',
          d: geometry.downBody,
          fill: DOWN_COLOR,
          shapeRendering: 'crispEdges',
        }),
      )

      if (geometry.maPaths) {
        children.push(
          h('path', {
            key: 'ma5',
            d: geometry.maPaths.ma5,
            fill: 'none',
            stroke: '#d99b3f',
            strokeWidth: 1,
            strokeOpacity: 0.85,
          }),
          h('path', {
            key: 'ma20',
            d: geometry.maPaths.ma20,
            fill: 'none',
            stroke: '#5b8def',
            strokeWidth: 1,
            strokeOpacity: 0.85,
          }),
        )
      }

      children.push(
        h(
          'g',
          { key: 'last' },
          h('line', {
            x1: geometry.plotLeft,
            x2: geometry.plotRight,
            y1: geometry.lastY,
            y2: geometry.lastY,
            stroke: 'currentColor',
            strokeWidth: 1,
            strokeOpacity: 0.3,
            strokeDasharray: '3 3',
          }),
        ),
      )

      children.push(
        h(
          'g',
          { key: 'dates' },
          geometry.dateLabels.map((label, index) =>
            h(
              'text',
              {
                key: `date-${index}`,
                x: label.x,
                y: geometry.volumeBottom + 10,
                fontSize: 9,
                fill: 'currentColor',
                fillOpacity: 0.5,
                textAnchor: label.anchor,
              },
              label.text,
            ),
          ),
        ),
      )

      if (hoverIndex >= 0 && hoverIndex < geometry.count) {
        const x = round2(geometry.xOf(hoverIndex))
        children.push(
          h('line', {
            key: 'crosshair',
            x1: x,
            x2: x,
            y1: geometry.priceTop,
            y2: geometry.volumeBottom,
            stroke: 'currentColor',
            strokeWidth: 1,
            strokeOpacity: 0.28,
            strokeDasharray: '2 2',
            pointerEvents: 'none',
          }),
        )
      }

      children.push(
        h('rect', {
          key: 'hit',
          x: geometry.plotLeft,
          y: geometry.priceTop,
          width: Math.max(1, geometry.plotRight - geometry.plotLeft),
          height: Math.max(1, geometry.volumeBottom - geometry.priceTop),
          fill: 'transparent',
          style: { cursor: 'crosshair' },
          onPointerMove: handleMove,
          onPointerLeave: handleLeave,
        }),
      )

      return h(
        'svg',
        {
          ref: svgRef,
          width: geometry.width,
          height: CHART_H,
          viewBox: `0 0 ${geometry.width} ${CHART_H}`,
          role: 'img',
          'aria-label': language === 'en' ? 'candlestick chart' : '日K蜡烛图',
          style: { display: 'block', overflow: 'visible' },
        },
        children,
      )
    }

    function sliceVolumeBars(geometry) {
      return h('path', {
        key: 'volume-bars',
        d: geometry.volumePath,
        fill: 'currentColor',
        fillOpacity: 0.18,
      })
    }

    // -----------------------------------------------------------------------
    // Card
    // -----------------------------------------------------------------------

    function ErrorBody({ chart, t }) {
      const reason =
        chart.error === 'refresh-failed' ? t('stopped', { date: chart.lastDate ?? t('unknownDate') })
        : chart.error === 'refresh-running' ? t('waiting')
        : chart.error === 'no-cache'
          ? t('noCache')
          : chart.error === 'empty-cache'
            ? t('emptyCache')
            : chart.error === 'read-failed'
              ? t('readFailed')
              : String(chart.error || t('emptyCache'))
      return h(
        'div',
        { className: 'kb-empty' },
        h('span', { className: 'kb-empty-title' }, reason),
        h(
          'span',
          { className: 'kb-empty-hint' },
          chart.error === 'no-cache'
            ? t('noCacheHint')
            : String(chart.message || chart.csvPath || ''),
        ),
      )
    }

    function SymbolCard({ chart, range, showMA, t, language }) {
      const candles = Array.isArray(chart.candles) ? chart.candles : []
      const slice = useMemo(
        () => candles.slice(-Math.min(range, candles.length)),
        [candles, range],
      )
      const averages = useMemo(() => movingAverages(candles, [5, 20]), [candles])
      const containerRef = useRef(null)
      const width = useElementWidth(containerRef, 360)
      const [hoverIndex, setHoverIndex] = useState(-1)

      useEffect(() => {
        setHoverIndex(-1)
      }, [range])

      const geometry = useMemo(() => {
        if (!slice.length) return null
        const built = buildGeometry(slice, averages, width, showMA)
        built.count = slice.length
        built.volumePath = buildVolumePath(slice, built)
        return built
      }, [slice, averages, width, showMA])

      if (chart.error || !geometry) {
        return h(
          'article',
          { className: 'kb-card' },
          h(
            'div',
            { className: 'kb-card-head' },
            h(
              'div',
              { className: 'kb-symbol' },
              h('span', { className: 'kb-code' }, chart.code),
            ),
          ),
          h(ErrorBody, { chart, t }),
        )
      }

      const index = hoverIndex >= 0 && hoverIndex < slice.length ? hoverIndex : slice.length - 1
      const candle = slice[index]
      const previousIndex = candles.length - slice.length + index - 1
      const previous = previousIndex >= 0 ? candles[previousIndex] : null
      const changePct =
        previous && previous[4]
          ? ((candle[4] - previous[4]) / previous[4]) * 100
          : null
      const tone = toneOf(changePct)

      return h(
        'article',
        { className: 'kb-card' },
        h(
          'div',
          { className: 'kb-card-head' },
          h(
            'div',
            { className: 'kb-symbol' },
            h('span', { className: 'kb-code' }, chart.code),
            chart.name ? h('span', { className: 'kb-name', title: chart.name }, chart.name) : null,
          ),
          h(
            'div',
            { className: 'kb-quote' },
            h('span', { className: 'kb-last' }, formatPrice(candle[4])),
            h('span', { className: `kb-chg kb-${tone}` }, formatPercent(changePct)),
          ),
        ),
        h(
          'div',
          { className: 'kb-readout' },
          h('span', { className: 'kb-readout-date' }, candle[0]),
          h('span', null, `${t('open')} ${formatPrice(candle[1])}`),
          h('span', null, `${t('high')} ${formatPrice(candle[2])}`),
          h('span', null, `${t('low')} ${formatPrice(candle[3])}`),
          h('span', null, `${t('close')} ${formatPrice(candle[4])}`),
          h('span', { className: `kb-${tone}` }, formatPercent(changePct)),
          h('span', null, `${t('volume')} ${formatVolume(candle[5])}`),
        ),
        h(
          'div',
          { className: 'kb-chart', ref: containerRef },
          h(CandleChart, {
            geometry,
            hoverIndex,
            onHover: setHoverIndex,
            language,
          }),
        ),
        h(
          'div',
          { className: 'kb-card-foot' },
          h('span', null, `${chart.lastDate || '—'} · ${t('bars', { n: slice.length })}`),
          Number.isFinite(chart.staleDays) && chart.staleDays > 0
            ? h('span', { className: 'kb-warn' }, t('staleDays', { n: chart.staleDays }))
            : h('span', { className: 'kb-muted' }, t('upToDate')),
        ),
      )
    }

    function buildVolumePath(slice, geometry) {
      const count = slice.length
      const width = Math.max(1, Math.min(geometry.step * 0.6, 14))
      let path = ''
      let volumeMax = 0
      for (const candle of slice) if (candle[5] > volumeMax) volumeMax = candle[5]
      if (!(volumeMax > 0)) volumeMax = 1
      for (let index = 0; index < count; index += 1) {
        const volume = slice[index][5]
        if (!Number.isFinite(volume)) continue
        const height = (volume / volumeMax) * VOL_H
        if (height <= 0.2) continue
        const x = geometry.plotLeft + index * geometry.step + (geometry.step - width) / 2
        const y = geometry.volumeBottom - height
        path += `M${round2(x)} ${round2(y)}h${round2(width)}v${round2(height)}h${round2(-width)}z`
      }
      return path
    }

    // -----------------------------------------------------------------------
    // Page
    // -----------------------------------------------------------------------

    function NavIcon({ size = 16 }) {
      return h(
        'svg',
        { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', 'aria-hidden': true },
        h('path', { d: 'M3 4.5h18', stroke: 'currentColor', strokeOpacity: 0.35, strokeWidth: 1.2, strokeLinecap: 'round' }),
        h('path', { d: 'M3 19.5h18', stroke: 'currentColor', strokeOpacity: 0.35, strokeWidth: 1.2, strokeLinecap: 'round' }),
        h('path', { d: 'M6.5 8.2V5.8M6.5 15.4v-2.2', stroke: 'currentColor', strokeWidth: 1.2, strokeLinecap: 'round' }),
        h('rect', { x: 4.6, y: 8.2, width: 3.8, height: 5.0, rx: 0.7, fill: 'currentColor' }),
        h('path', { d: 'M12 6.4V4.5M12 17.6v-2.4', stroke: 'currentColor', strokeWidth: 1.2, strokeLinecap: 'round' }),
        h('rect', { x: 10.1, y: 6.4, width: 3.8, height: 8.8, rx: 0.7, fill: 'currentColor', fillOpacity: 0.45 }),
        h('path', { d: 'M17.6 10.6V8.5M17.6 18.2v-2.3', stroke: 'currentColor', strokeWidth: 1.2, strokeLinecap: 'round' }),
        h('rect', { x: 15.7, y: 10.6, width: 3.8, height: 5.3, rx: 0.7, fill: 'currentColor' }),
      )
    }

    const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

    function BoardPage(props) {
      const { locale } = props || {}
      const t = useI18n(locale)
      const language = activeLanguage(locale)
      const [reloadKey, setReloadKey] = useState(0)
      const [state, setState] = useState({ status: 'loading', data: null, error: null })
      const [range, setRange] = useState(DEFAULT_RANGE)
      const [showMA, setShowMA] = useState(true)
      const [job, setJob] = useState(null)
      const [busy, setBusy] = useState(false)
      const aliveRef = useRef(true)

      useEffect(() => {
        aliveRef.current = true
        return () => {
          aliveRef.current = false
        }
      }, [])

      useEffect(() => {
        const controller = new AbortController()
        let active = true
        setState((previous) => ({ status: previous.data ? 'refreshing' : 'loading', data: previous.data, error: null }))
        fetch(BOARD_PATH, { signal: controller.signal, cache: 'no-store' })
          .then((response) => {
            if (!response.ok) throw new Error(`HTTP ${response.status}`)
            return response.json()
          })
          .then((data) => {
            if (!active) return
            if (!data || data.ok === false) {
              setState({ status: 'error', data: null, error: data?.message || data?.error || 'invalid-payload' })
              return
            }
            setState({ status: 'ok', data, error: null })
            if (data.refresh) setJob(data.refresh)
          })
          .catch((error) => {
            if (!active || error?.name === 'AbortError') return
            setState({ status: 'error', data: null, error: String(error?.message || error) })
          })
        return () => {
          active = false
          controller.abort()
        }
      }, [reloadKey])

      const startRefresh = useCallback(async () => {
        if (busy) return
        setBusy(true)
        setState({ status: 'refreshing', data: null, error: null })
        setJob({ state: 'running', done: 0, total: 0, current: null, message: null })
        try {
          const response = await fetch(REFRESH_PATH, {
            method: 'POST',
            headers: { 'content-type': 'application/json' },
            body: '{}',
          })
          const body = await response.json().catch(() => null)
          if (!body?.job || (!response.ok && response.status !== 409)) {
            throw new Error(body?.message || body?.error || 'refresh-request-failed')
          }
          setJob(body.job)
          for (let round = 0; round < POLL_MAX_ROUNDS; round += 1) {
            await delay(POLL_INTERVAL_MS)
            if (!aliveRef.current) return
            const status = await fetch(REFRESH_PATH, { cache: 'no-store' })
              .then((item) => item.json())
              .catch(() => null)
            if (!status?.ok || !status.job) throw new Error('refresh-status-unavailable')
            setJob(status.job)
            if (['done', 'error'].includes(status.job.state)) {
              setReloadKey(value => value + 1)
              return
            }
          }
          throw new Error('refresh-timeout')
        } catch (error) {
          if (aliveRef.current) setState({ status: 'error', data: null, error: t('jobError', { message: error.message }) })
        } finally {
          if (aliveRef.current) setBusy(false)
        }
      }, [busy, t])

      const data = state.data
      const charts = Array.isArray(data?.charts) ? data.charts : []
      const symbolCount = charts.length
      const jobText = jobTextOf(job, t)

      return h(
        'div',
        { className: 'kb-page' },
        h('style', { key: 'kb-style' }, CSS),
        h(
          'div',
          { className: 'kb-inner' },
          h(
            'header',
            { className: 'kb-header' },
            h(
              'div',
              null,
              h('h1', { className: 'kb-title' }, t('title')),
              h('p', { className: 'kb-sub' }, t('subtitle')),
            ),
            h(
              'div',
              { className: 'kb-toolbar' },
              h(
                'div',
                { className: 'kb-chipgroup', role: 'group', 'aria-label': t('range') },
                RANGE_OPTIONS.map((option) =>
                  h(
                    'button',
                    {
                      key: option,
                      type: 'button',
                      className: 'kb-chip',
                      'aria-pressed': option === range,
                      onClick: () => setRange(option),
                    },
                    t('rangeDays', { n: option }),
                  ),
                ),
              ),
              h(
                'button',
                {
                  type: 'button',
                  className: 'kb-chip',
                  'aria-pressed': showMA,
                  onClick: () => setShowMA((value) => !value),
                },
                t('ma'),
              ),
              data?.refreshEnabled === false
                ? null
                : h(
                    'button',
                    {
                      type: 'button',
                      className: 'kb-button',
                      onClick: startRefresh,
                      disabled: busy || state.status === 'loading' || state.status === 'refreshing',
                    },
                    busy ? t('refreshing') : t('refresh'),
                  ),
            ),
          ),
          state.status === 'loading'
            ? h('div', { className: 'kb-empty kb-empty-block' }, h('span', { className: 'kb-empty-title' }, t('loading')))
            : null,
          state.status === 'error'
            ? h(
                'div',
                { className: 'kb-empty kb-empty-block' },
                h('span', { className: 'kb-empty-title' }, t('loadFailed', { reason: state.error || t('unknownError') })),
                h('span', { className: 'kb-empty-hint' }, t('routeMissing')),
                h(
                  'button',
                  { type: 'button', className: 'kb-chip', onClick: () => setReloadKey((value) => value + 1) },
                  t('retry'),
                ),
              )
            : null,
          data
            ? h(
                'div',
                { className: 'kb-meta' },
                h('span', null, h('strong', null, t('count', { n: symbolCount }))),
                h(
                  'span',
                  null,
                  data.dataDate ? t('dataDate', { date: data.dataDate }) : t('noDataDate'),
                ),
                Number.isFinite(data.staleDays) && data.staleDays > 0
                  ? h('span', { className: 'kb-warn' }, t('staleDays', { n: data.staleDays }))
                  : null,
                h('span', { title: data.cacheDir || '' }, `${t('source')} ${data.cacheDir || '—'}`),
                h('span', { title: data.cacheDir || '' }, `${t('maxBars', { n: data.maxDays })}`),
                jobText ? h('span', { className: job?.state === 'error' ? 'kb-warn' : 'kb-muted' }, jobText) : null,
              )
            : null,
          data && charts.length === 0
            ? h('div', { className: 'kb-empty kb-empty-block' }, h('span', { className: 'kb-empty-title' }, t('zeroSymbols')))
            : null,
          h(
            'div',
            { className: 'kb-grid' },
            charts.map((chart) =>
              h(SymbolCard, {
                key: chart.code,
                chart,
                range,
                showMA,
                t,
                language,
              }),
            ),
          ),
        ),
      )
    }

    function jobTextOf(job, t) {
      if (!job) return ''
      if (job.state === 'running') {
        return job.current
          ? t('jobRunning', { done: job.done || 0, total: job.total || 0, current: job.current })
          : t('jobRunningNoCurrent', { done: job.done || 0, total: job.total || 0 })
      }
      if (job.state === 'done') return t('jobDone', { message: job.message || '' })
      if (job.state === 'error') return t('jobError', { message: job.message || t('unknownError') })
      if (job.state === 'disabled') return job.message || t('disabled')
      return ''
    }

    // -----------------------------------------------------------------------
    // Styles
    // -----------------------------------------------------------------------

    const CSS = `
.kb-page {
  --kb-up: ${UP_COLOR};
  --kb-down: ${DOWN_COLOR};
  --kb-flat: ${FLAT_COLOR};
  height: 100%; min-height: 0; overflow: auto; box-sizing: border-box;
  padding: 20px clamp(14px, 3vw, 32px) 32px;
  color: var(--dsw-alias-label-primary, #1f2329);
}
.kb-inner { max-width: 1680px; margin: 0 auto; display: flex; flex-direction: column; gap: 14px; }
.kb-header { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
.kb-title { margin: 0; font-size: 18px; font-weight: 600; letter-spacing: .01em; }
.kb-sub { margin: 5px 0 0; font-size: 12px; line-height: 1.5; color: var(--dsw-alias-label-secondary, #6b7280); }
.kb-toolbar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.kb-chipgroup { display: inline-flex; align-items: center; gap: 4px; padding: 2px; border-radius: 999px;
  background: var(--dsw-alias-bg-layer-2, rgba(128,128,128,.08)); }
.kb-chip, .kb-button {
  font: inherit; cursor: pointer; color: inherit; white-space: nowrap;
  transition: background-color .15s ease, border-color .15s ease, color .15s ease, opacity .15s ease;
}
.kb-chip { font-size: 12px; line-height: 18px; padding: 4px 12px; border-radius: 999px;
  border: 1px solid transparent; background: transparent; }
.kb-chip:hover { background: var(--dsw-alias-bg-layer-1, rgba(128,128,128,.14)); }
.kb-chip[aria-pressed="true"] { background: var(--dsw-alias-brand-primary, #4d6bfe); color: #fff; }
.kb-button { font-size: 13px; padding: 7px 16px; border-radius: 8px;
  border: 1px solid var(--dsw-alias-border-l2, rgba(128,128,128,.4)); background: transparent; }
.kb-button:hover:not(:disabled) { background: var(--dsw-alias-bg-layer-2, rgba(128,128,128,.12)); }
.kb-button:disabled, .kb-chip:disabled { opacity: .55; cursor: default; }
.kb-chip:focus-visible, .kb-button:focus-visible { outline: 2px solid var(--dsw-alias-brand-primary, #4d6bfe); outline-offset: 2px; }
.kb-meta { display: flex; align-items: center; gap: 8px 16px; flex-wrap: wrap; font-size: 12px;
  color: var(--dsw-alias-label-secondary, #6b7280); }
.kb-meta strong { font-weight: 600; color: var(--dsw-alias-label-primary, inherit); }
.kb-muted { color: var(--dsw-alias-label-secondary, #6b7280); }
.kb-warn { color: var(--dsw-alias-state-warn-primary, #c47f17); }
.kb-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(330px, 1fr)); gap: 12px; }
.kb-card { display: flex; flex-direction: column; gap: 6px; min-width: 0;
  border: 1px solid var(--dsw-alias-border-l1, rgba(128,128,128,.22)); border-radius: 12px;
  background: var(--dsw-alias-bg-layer-1, transparent); padding: 10px 12px; }
.kb-card-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; }
.kb-symbol { display: flex; align-items: baseline; gap: 6px; min-width: 0; }
.kb-code { font: 600 13px/1.3 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; letter-spacing: .02em; }
.kb-name { font-size: 12px; color: var(--dsw-alias-label-secondary, #6b7280); white-space: nowrap;
  overflow: hidden; text-overflow: ellipsis; }
.kb-quote { display: flex; align-items: baseline; gap: 6px; white-space: nowrap; font-variant-numeric: tabular-nums; }
.kb-last { font-size: 14px; font-weight: 600; }
.kb-chg { font-size: 12px; }
.kb-up { color: var(--kb-up); }
.kb-down { color: var(--kb-down); }
.kb-flat { color: var(--kb-flat); }
.kb-readout { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 11px; line-height: 1.4;
  color: var(--dsw-alias-label-secondary, #6b7280); font-variant-numeric: tabular-nums; min-height: 16px; }
.kb-readout-date { font-weight: 600; color: var(--dsw-alias-label-primary, inherit); }
.kb-chart { position: relative; min-width: 0; margin-top: 2px; }
.kb-card-foot { display: flex; align-items: center; justify-content: space-between; gap: 8px;
  font-size: 11px; color: var(--dsw-alias-label-secondary, #6b7280); font-variant-numeric: tabular-nums; }
.kb-empty { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px;
  min-height: 150px; padding: 12px; text-align: center; font-size: 12px;
  color: var(--dsw-alias-label-secondary, #6b7280); }
.kb-empty-block { min-height: 180px; border: 1px dashed var(--dsw-alias-border-l1, rgba(128,128,128,.3));
  border-radius: 12px; }
.kb-empty-title { font-size: 13px; font-weight: 600; color: var(--dsw-alias-label-primary, inherit); }
.kb-empty-hint { font-size: 11px; line-height: 1.6; max-width: 46ch; word-break: break-word; }
@media (pointer: coarse) { .kb-chip, .kb-button { min-height: 34px; } }
`

    // -----------------------------------------------------------------------
    // Plugin
    // -----------------------------------------------------------------------

    function apply(ctx) {
      const slots = ctx.slots
      if (!slots) {
        console.error('[kline-board] slots service unavailable; panel not registered')
        return
      }
      const locale = typeof ctx.get === 'function' ? ctx.get('locale') : ctx.locale
      const disposers = []

      const install = (label, factory) => {
        try {
          const dispose = factory()
          if (typeof dispose === 'function') disposers.push(dispose)
        } catch (error) {
          console.error(`[kline-board] ${label} registration failed`, error)
        }
      }

      install('sidebar.panellist', () =>
        slots.inject('sidebar.panellist', () =>
          slots.register(
            {
              name: 'sidebar.panellist',
              id: PANEL_ID,
              order: 30,
              label: () => translate(activeLanguage(locale), 'navLabel'),
            },
            NavIcon,
          ),
        ),
      )

      install('main', () =>
        slots.inject('main', () =>
          slots.register(
            {
              name: 'main',
              key: PANEL_ID,
              inject: () => ({ locale }),
            },
            BoardPage,
          ),
        ),
      )

      ctx.effect(
        () => () => {
          for (const dispose of disposers.reverse()) dispose()
        },
        'kline-board.client',
      )
    }

    return {
      name: MODULE_NAME,
      inject: ['slots'],
      apply,
    }
  },
})
