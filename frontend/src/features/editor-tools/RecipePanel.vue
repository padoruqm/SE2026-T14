<script setup lang="ts">
import { computed } from 'vue'

import { describeEffect, describeOp, moveOp, removeOp, type Recipe } from './recipe'
import SaveStatus from './SaveStatus.vue'
import ToolIcon, { type ToolIconName } from './ToolIcon.vue'
import { useRecipe } from './useRecipe'
import type { EditorToolProps } from './props'

const props = defineProps<EditorToolProps>()
const emit = defineEmits<{ 'recipe-changed': [recipe: Recipe] }>()

const { recipe, loaded, loading, saveState, error, update, clearError, store } = useRecipe(
  () => props.siteId,
)

const ICONS: Record<string, ToolIconName> = {
  classFilter: 'filter',
  box: 'box',
  polygon: 'polygon',
}

const items = computed(() =>
  recipe.value.ops.map((op, index) => ({
    key: `${index}-${op.type}`,
    icon: ICONS[op.type] ?? 'list',
    summary: describeOp(op),
    effect: describeEffect(op),
  })),
)

function change(next: (recipe: Recipe) => Recipe): void {
  if (props.readonly) return
  if (update(next)) emit('recipe-changed', store.value.recipe.value)
}

const remove = (index: number) => change((current) => removeOp(current, index))
const move = (index: number, by: number) => change((current) => moveOp(current, index, index + by))
</script>

<template>
  <section class="recipe-panel" aria-labelledby="recipe-heading">
    <h2 id="recipe-heading">
      Recipe
      <span v-if="items.length > 0" class="count">{{ items.length }}</span>
    </h2>

    <p v-if="loading && !loaded" class="muted" role="status">Loading the recipe…</p>
    <template v-else>
      <ol v-if="items.length > 0" class="ops" aria-label="Operations in order">
        <li v-for="(item, index) in items" :key="item.key" class="op">
          <span class="op-icon"><ToolIcon :name="item.icon" :size="16" /></span>
          <span class="op-text">
            <span class="op-summary">{{ item.summary }}</span>
            <span class="op-effect muted">{{ item.effect }}</span>
          </span>
          <span v-if="!readonly" class="op-actions">
            <button
              type="button"
              class="ghost"
              :disabled="index === 0"
              :aria-label="`Move step ${index + 1} up`"
              @click="move(index, -1)"
            >
              <ToolIcon name="up" :size="14" />
            </button>
            <button
              type="button"
              class="ghost"
              :disabled="index === items.length - 1"
              :aria-label="`Move step ${index + 1} down`"
              @click="move(index, 1)"
            >
              <ToolIcon name="down" :size="14" />
            </button>
            <button
              type="button"
              class="ghost"
              :aria-label="`Remove step ${index + 1}`"
              @click="remove(index)"
            >
              <ToolIcon name="trash" :size="14" />
            </button>
          </span>
        </li>
      </ol>
      <p v-else-if="loaded" class="empty muted">
        No edits yet. Add a class filter, a box section or a polygon cut and it is listed here.
      </p>
      <p v-if="readonly && items.length > 0" class="muted note">View only: the recipe is locked.</p>
      <p v-else-if="items.length > 1" class="muted note">
        Steps run from the top. The result is rebuilt from the original tiles.
      </p>
    </template>

    <SaveStatus :state="saveState" :error="error" @dismiss="clearError" />
  </section>
</template>

<style scoped>
.recipe-panel {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

h2 {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-lg);
}

.count {
  min-width: 1.25rem;
  padding: 0 var(--space-1);
  border-radius: 999px;
  background: var(--color-surface-hover);
  color: var(--color-text-muted);
  font-size: var(--text-xs);
  font-weight: 600;
  text-align: center;
}

.ops {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}

.op {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2);
  border: 1px solid var(--color-border);
  border-radius: var(--radius);
  background: var(--color-surface-raised);
}

.op-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 1.75rem;
  height: 1.75rem;
  border-radius: var(--radius-sm);
  background: var(--color-bg);
  color: var(--color-accent);
}

.op-text {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
}

.op-summary {
  overflow-wrap: anywhere;
  font-weight: 500;
}

.op-effect {
  font-size: var(--text-xs);
}

.op-actions {
  display: flex;
  flex: none;
}

.op-actions button {
  min-height: 1.5rem;
  padding: 0 var(--space-1);
}

.empty {
  padding: var(--space-4);
  border: 1px dashed var(--color-border-strong);
  border-radius: var(--radius);
  text-align: center;
}

.note {
  font-size: var(--text-xs);
}
</style>
