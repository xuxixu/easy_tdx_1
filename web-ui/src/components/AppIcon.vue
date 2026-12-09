<script setup lang="ts">
// 全站线性图标：统一 1.6px 描边、currentColor 跟随文字色。
// 不引图标库——只收当前实际用到的形状，新增时在这里补一条 path。
withDefaults(
  defineProps<{
    name:
      | 'palette'
      | 'sun'
      | 'moon'
      | 'bug'
      | 'menu'
      | 'close'
      | 'download'
      | 'check'
      | 'alert'
      | 'chevron-down'
      | 'refresh'
      | 'search'
      | 'plus'
      | 'trash'
    size?: number
  }>(),
  { size: 16 },
)
</script>

<template>
  <svg
    :width="size"
    :height="size"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.6"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
    focusable="false"
  >
    <template v-if="name === 'palette'">
      <path d="M12 3a9 9 0 0 0 0 18h1.4a2 2 0 0 0 1.6-3.2 2 2 0 0 1 1.6-3.2H18a3 3 0 0 0 3-3A9 9 0 0 0 12 3Z" />
      <circle cx="7.5" cy="10.5" r="1" fill="currentColor" stroke="none" />
      <circle cx="10" cy="7" r="1" fill="currentColor" stroke="none" />
      <circle cx="14.5" cy="7.2" r="1" fill="currentColor" stroke="none" />
      <circle cx="17.2" cy="10.2" r="1" fill="currentColor" stroke="none" />
    </template>
    <template v-else-if="name === 'sun'">
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
    </template>
    <template v-else-if="name === 'moon'">
      <path d="M20.98 12.49a9 9 0 1 1-9.47-9.47c.4-.02.62.46.4.8a6 6 0 0 0 8.27 8.27c.34-.21.82 0 .8.4" />
    </template>
    <template v-else-if="name === 'bug'">
      <rect x="8" y="7" width="8" height="12" rx="4" />
      <path d="M9.5 7 8 4.5M14.5 7 16 4.5M8 11H4.5M8 15H4.5M16 11h3.5M16 15h3.5M9.5 19l-1.5 2M14.5 19l1.5 2" />
    </template>
    <template v-else-if="name === 'menu'">
      <path d="M4 7h16M4 12h16M4 17h16" />
    </template>
    <template v-else-if="name === 'close'">
      <path d="m6 6 12 12M18 6 6 18" />
    </template>
    <template v-else-if="name === 'download'">
      <path d="M12 4v10m0 0 4-4m-4 4-4-4M5 18v2h14v-2" />
    </template>
    <template v-else-if="name === 'check'">
      <path d="m5 12.5 4.5 4.5L19 7" />
    </template>
    <template v-else-if="name === 'alert'">
      <path d="M12 4 3.5 20h17L12 4Z" />
      <path d="M12 10v4" />
      <circle cx="12" cy="17" r=".8" fill="currentColor" stroke="none" />
    </template>
    <template v-else-if="name === 'chevron-down'">
      <path d="m6 9 6 6 6-6" />
    </template>
    <template v-else-if="name === 'refresh'">
      <path d="M20 11a8 8 0 1 0-2.3 6.7" />
      <path d="M20 4v7h-7" />
    </template>
    <template v-else-if="name === 'search'">
      <circle cx="11" cy="11" r="6.5" />
      <path d="m16 16 4 4" />
    </template>
    <template v-else-if="name === 'plus'">
      <path d="M12 5v14M5 12h14" />
    </template>
    <template v-else-if="name === 'trash'">
      <path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6" />
    </template>
  </svg>
</template>
