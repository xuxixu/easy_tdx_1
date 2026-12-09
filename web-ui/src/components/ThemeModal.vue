<script setup lang="ts">
// 主题切换弹窗：顶栏调色板图标唤起。点卡片即生效并持久化，弹窗不自动关——
// 留在原地才能横向比较两套配色，确认手再关。
//
// 每张卡片自带一块用「该主题自己的变量」画的色板预览（不是截图），
// 所以新增主题无需维护第二份预览图。
import { onBeforeUnmount, onMounted } from 'vue'

import AppIcon from './AppIcon.vue'
import { THEMES, applyTheme, currentTheme } from '../theme'

const emit = defineEmits<{ close: [] }>()

function pick(id: string) {
  applyTheme(id)
}

function onKey(e: KeyboardEvent) {
  if (e.key === 'Escape') emit('close')
}

onMounted(() => window.addEventListener('keydown', onKey))
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <div class="modal-overlay" @click.self="emit('close')">
    <div class="modal" role="dialog" aria-modal="true" aria-label="主题">
      <header class="modal-head">
        <h3>
          <AppIcon name="palette" :size="16" />
          外观
        </h3>
        <button class="modal-close" aria-label="关闭主题弹窗" @click="emit('close')">
          <AppIcon name="close" :size="16" />
        </button>
      </header>
      <p class="modal-desc">
        选择后立即生效并记住。涨跌红绿是 A 股语义约定，明暗两套主题下都保持同一套含义。
      </p>
      <div class="theme-list">
        <button
          v-for="t in THEMES"
          :key="t.id"
          class="theme-card"
          :class="{ active: t.id === currentTheme.id }"
          @click="pick(t.id)"
        >
          <!-- 缩略预览：用该主题真实的底色/描边画一个迷你窗口 -->
          <span
            class="preview"
            :style="{ background: t.swatch[0], borderColor: t.vars['--border'] }"
          >
            <i class="pv-side" :style="{ background: t.vars['--bg-panel'], borderColor: t.vars['--border'] }" />
            <i class="pv-card" :style="{ background: t.vars['--bg-panel'], borderColor: t.vars['--border'] }" />
            <i class="pv-pill" :style="{ background: t.swatch[2] }" />
            <i class="pv-up" :style="{ background: t.vars['--up'] }" />
            <i class="pv-down" :style="{ background: t.vars['--down'] }" />
          </span>
          <span class="meta">
            <span class="name">
              {{ t.label }}
              <em v-if="t.id === currentTheme.id" class="cur">当前</em>
            </span>
            <span class="desc">{{ t.desc }}</span>
          </span>
          <span v-if="t.id === currentTheme.id" class="tick">
            <AppIcon name="check" :size="14" />
          </span>
        </button>
      </div>
      <div class="modal-actions">
        <button class="primary" @click="emit('close')">完成</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.modal-overlay {
  position: fixed;
  inset: 0;
  background: var(--overlay);
  backdrop-filter: blur(6px);
  -webkit-backdrop-filter: blur(6px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 12px;
  z-index: 1150;
}
.modal {
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 0 18px 16px;
  width: 420px;
  max-width: 92vw;
  max-height: 90dvh;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
  backdrop-filter: var(--blur);
  -webkit-backdrop-filter: var(--blur);
  box-shadow: var(--shadow);
}
.modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 44px;
  margin: 0 -18px;
  padding: 0 12px 0 18px;
  border-bottom: 1px solid var(--hairline);
}
.modal-head h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--fs-md);
  font-weight: 590;
}
.modal-close {
  width: 28px;
  height: 28px;
  padding: 0;
  border-color: transparent;
  background: transparent;
  color: var(--text-muted);
}
.modal-close:hover {
  background: var(--bg-hover);
  color: var(--text);
}
.modal-desc {
  font-size: var(--fs-sm);
  color: var(--text-muted);
  line-height: 1.55;
}
.theme-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.theme-card {
  display: flex;
  align-items: center;
  gap: 12px;
  height: auto;
  padding: 10px;
  text-align: left;
  background: var(--bg-hover);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
}
.theme-card:hover {
  background: var(--bg-active);
  border-color: var(--border-strong);
}
.theme-card.active {
  border-color: var(--accent-line);
  background: var(--accent-soft);
}
/* 迷你窗口缩略：侧栏 + 一张卡片 + 强调胶囊 + 一对涨跌点 */
.preview {
  position: relative;
  flex-shrink: 0;
  width: 66px;
  height: 44px;
  border: 1px solid;
  border-radius: var(--radius-sm);
  overflow: hidden;
}
.preview i {
  position: absolute;
  display: block;
  border-radius: var(--radius-xs);
}
.pv-side {
  inset: 4px auto 4px 4px;
  width: 14px;
  border: 1px solid;
}
.pv-card {
  inset: 4px 4px auto 22px;
  height: 19px;
  border: 1px solid;
}
.pv-pill {
  left: 24px;
  bottom: 6px;
  width: 22px;
  height: 6px;
  border-radius: var(--radius-xs);
}
.pv-up {
  left: 50px;
  bottom: 6px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
}
.pv-down {
  left: 57px;
  bottom: 6px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
}
.meta {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}
.name {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--fs-base);
  color: var(--text);
  font-weight: 590;
}
.cur {
  padding: 0 6px;
  font-size: var(--fs-2xs);
  font-style: normal;
  font-weight: 510;
  line-height: 16px;
  color: var(--accent);
  border: 1px solid var(--accent-line);
  border-radius: 999px;
}
.desc {
  font-size: var(--fs-xs);
  line-height: 1.45;
  color: var(--text-dim);
}
.tick {
  margin-left: auto;
  display: inline-flex;
  color: var(--accent);
}
.modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 2px;
}

@media (max-width: 640px) {
  .modal {
    width: 100%;
    max-width: 100%;
    max-height: 86dvh;
    padding: 0 14px 14px;
  }
  .modal-head {
    margin: 0 -14px;
    padding: 0 8px 0 14px;
  }
}
</style>
