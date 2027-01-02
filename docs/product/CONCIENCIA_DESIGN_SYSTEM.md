# CONCIENCIA DESIGN SYSTEM — Update 4.1

Sistema visual compartido entre **Conciencia Local** (Hub embebido) y **Conciencia Connected** (`ai.conciencia.software`). Tokens tomados de `conciencia-software` (`controlplane-web`, `app/globals.css`).

## 1. Tokens (fuente de verdad: `conciencia-software/app/globals.css`)

| Token | Dark | Light (Hub) | Uso |
|-------|------|-------------|-----|
| `--background-deep` | `#080a12` | `#f6f7fb` | fondo de chrome (topbar/sidebar) |
| `--background` | `#0b0e19` | `#ffffff` | fondo de contenido |
| `--surface` | `#101426` | `#f2f4fa` | tarjetas, inputs |
| `--surface-raised` | `#171b33` | `#e9ecf6` | tarjetas destacadas, hover |
| `--border-subtle` | `#242944` | `#d5daea` | separadores |
| `--border-strong` | `#3d456d` | `#b9c1d8` | foco/hover de bordes |
| `--text-primary` | `#c9d1ff` | `#141a33` | texto principal (AAA sobre background-deep: ~13.4:1) |
| `--text-secondary` | `#969fc7` | `#414a70` | texto secundario (~7.5:1) |
| `--text-muted` | `#697398` | `#6b7391` | metadatos (~4.6:1, AA) |
| `--brand-violet` | `#7c6cff` | `#5b48e0` | acción primaria, item activo |
| `--brand-violet-hover` | `#9689ff` | `#4433c7` | hover |
| `--signal-cyan` | `#66d9e8` | `#0e7f92` | enlaces, comandos |
| `--signal-lilac` | `#c1b7ff` | `#4a3fc0` | cifras / encabezados de marca |
| `--success` / `--warning` / `--danger` | `#71d6a0` / `#e3b866` / `#ed7182` | `#1f8f5f` / `#9a6b12` / `#c23a4e` | estados |

Radios (`2/4/6 px` en la landing; `8/12 px` en el Hub por legibilidad web), duraciones `150/300 ms`, `focus-ring: 2px`.
Tipografía: `Geist Variable` (UI) + `JetBrains Mono Variable` (mono/CLI). En el Hub embebido sin fuentes externas: `ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto`.

## 2. Componentes

| Componente | Clases/estructura | Notas |
|-----------|-------------------|-------|
| Topbar | `.topbar` + `.brand` + `.badge` + `.kbtn` | brand con mark degradado violeta→cyan; badges de estado; botón de búsqueda con `Ctrl K` |
| Sidebar (IA) | `.side a[data-view]` | 6 destinos; activo con borde izquierdo violeta; en móvil pasa a fila horizontal scrolleable |
| Card | `.card` / `.card.raised` + `.tag` + `.k` (cifra) + `.m` (meta) | tarjetas de continuidad, workspaces, context packs |
| Row | `.row` + `.t` / `.d` | listas de actividad, misiones, deliverables, auditoría |
| Pill | `.pill.good/.warn/.bad` | estado legible por color **y** texto (no solo color) |
| Tabla | `table` | usada en Operator Mode (misiones, scheduler, seguridad) |
| Botones | `.btn` (primario violeta), `.btn.ghost` | acción primaria única por bloque |
| Diag row | `.diag` | diagnóstico accionable con estado + root |
| Command palette | `.palette` + `.res a` | `Ctrl+K`, filtro incremental, acciones CLI copiables al portapapeles |
| Login | `.login` | pide bearer token (local/staging); se guarda solo en `localStorage` |

## 3. Modos de densidad

- **Essential** (default): sidebar con 6 vistas; se oculta `Security & Activity` (clase `op-only`); Home muestra continuidad, quick actions, diagnósticos, actividad, misiones.
- **Operator**: muestra además tablas densas, auditoría MCP, scheduler y seguridad. **Mismas APIs** — solo cambia la presentación (`body.operator`).

## 4. Tema claro / oscuro

Switch `◐` en la topbar; persiste en `localStorage.hub_theme`; se aplica con `[data-theme="light"]` sobre las mismas variables. Sin imágenes ni sombras decorativas; solo contraste y jerarquía.

## 5. i18n

`es` (default) · `en` · `pt` en un diccionario `I18N` dentro de la página; selector en topbar; persiste en `localStorage.hub_lang`. Los nombres propios de datos (workspaces, misiones) no se traducen. La landing Next.js hoy es solo `es`; el sistema propone el mismo esquema `{es,en,pt}` para cuando se añada i18n allí (pendiente).

## 6. Accesibilidad

- Focus visible (`:focus-visible` 2px cyan).
- Estado por texto + color (`.pill`), no solo color.
- Contraste documentado arriba (AAA/AA).
- Navegación por teclado: `Ctrl+K` abre palette, `Esc` cierra; sidebar son `<a>` reales; botones con `aria-label`.
- Responsive: grid `auto-fill minmax(240px,1fr)`; sidebar colapsa a fila horizontal < 820 px.

## 7. Reglas de uso

1. Nada de tablas administrativas como vista principal: las tablas viven en Operator Mode.
2. Sin métricas decorativas: cada cifra en `.k` tiene una fuente real del `overview`.
3. Estados vacíos explícitos (`sin datos todavía`), nunca datos ficticios presentados como reales.
4. Solo tres acentos (violeta/cyan/lilac) + semánticos (success/warning/danger).
5. Capturas de referencia: `docs/product/screenshots/01…11`.
