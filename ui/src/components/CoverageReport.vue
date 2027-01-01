<script setup lang="ts">
// `carveout report`: rules by status, how every carve-out is handled, scenarios and lint.
import { computed, onMounted, ref } from 'vue'
import { api, type Report } from '../api'
import { href } from '../router'
import Loading from './Loading.vue'
import StatusPill from './StatusPill.vue'

const props = defineProps<{ pack: string }>()
const rep = ref<Report | null>(null)
const error = ref<string | null>(null)
onMounted(async () => {
  try {
    rep.value = await api.report(props.pack)
  } catch (e) {
    error.value = (e as Error).message
  }
})

const errors = computed(() => rep.value?.lint.filter((i) => i.severity === 'error') ?? [])
const warnings = computed(() => rep.value?.lint.filter((i) => i.severity !== 'error') ?? [])
const handledCounts = computed(() => {
  const c: Record<string, number> = {}
  for (const m of rep.value?.markers ?? []) {
    const k = m.status ?? 'unhandled'
    c[k] = (c[k] ?? 0) + 1
  }
  return c
})
const stats = computed(() => {
  const r = rep.value
  if (!r) return []
  const scenariosRun = r.scenarios?.run !== false
  return [
    { label: 'rules', value: r.rules.total },
    { label: 'carve-out markers in cited text', value: r.markers.length },
    { label: 'unhandled markers', value: r.unhandled_markers.length, good: r.unhandled_markers.length === 0 },
    { label: 'scenarios', value: scenariosRun ? (r.scenarios?.total ?? 0) : 'not run', good: scenariosRun ? undefined : false },
    {
      label: 'failing scenarios',
      value: scenariosRun ? (r.scenarios?.failing ?? 0) : 'not run',
      good: scenariosRun ? (r.scenarios?.failing ?? 0) === 0 : false,
    },
    { label: 'lint errors', value: errors.value.length, good: errors.value.length === 0 },
  ]
})
</script>

<template>
  <Loading v-if="!rep" :error="error" what="the coverage report (runs lint and every scenario)" />
  <div v-else class="space-y-5">
    <div class="rounded-md border-l-4 border-ink bg-ink/5 px-4 py-2.5 text-sm">
      <strong>The L1 guarantee.</strong> The ingester flags every carve-out in the regulation text ("unless", "except",
      "does not apply to", …). Lint L1 fails unless every marker of every provision a rule cites is
      <StatusPill status="encoded" /> as a condition, <StatusPill status="marked" /> as known but unencoded (so it
      escalates), or <StatusPill status="excluded" /> with a reason.
    </div>
    <dl class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
      <div v-for="s in stats" :key="s.label" class="card p-3">
        <dt class="text-xs text-ink/60">{{ s.label }}</dt>
        <dd class="mt-1 font-serif text-2xl" :class="s.good === true ? 'text-compliant' : s.good === false ? 'text-violation' : 'text-ink'">
          {{ s.value }}
        </dd>
      </div>
    </dl>
    <div class="grid gap-4 lg:grid-cols-3">
      <section class="card p-4">
        <h3 class="text-lg">Rules by status</h3>
        <ul class="mt-2 space-y-1 text-sm">
          <li v-for="(ids, st) in rep.rules.by_status" :key="st" class="flex items-center gap-2">
            <StatusPill :status="String(st)" /> {{ ids.length }}
            <span class="text-ink/50">(effective {{ rep.rules.by_effective_status[st]?.length ?? 0 }})</span>
          </li>
        </ul>
      </section>
      <section class="card p-4">
        <h3 class="text-lg">How the markers are handled</h3>
        <ul class="mt-2 space-y-1 text-sm">
          <li v-for="(n, st) in handledCounts" :key="st" class="flex items-center gap-2"><StatusPill :status="st === 'unhandled' ? null : String(st)" /> {{ n }}</li>
        </ul>
      </section>
      <section class="card p-4">
        <h3 class="text-lg">Corpus and delegation</h3>
        <p class="mt-2 text-sm text-ink/80">{{ Object.keys(rep.corpus.docs).length }} document(s), licences {{ rep.corpus.licences.join(', ') }}</p>
        <p v-if="rep.corpus.missing_docs.length" class="text-sm text-violation">missing: {{ rep.corpus.missing_docs.join(', ') }}</p>
        <p v-for="(d, k) in rep.delegates" :key="k" class="text-sm">delegates to <a :href="href('packs', String(k))">{{ k }}</a> {{ d?.version }}</p>
        <p class="mt-2 mono text-xs text-ink/50" :title="rep.pack_digest">digest {{ rep.pack_digest.slice(0, 24) }}…</p>
      </section>
    </div>
    <section class="card p-4">
      <h3 class="text-lg">Exceptions</h3>
      <details v-for="(list, st) in rep.exceptions" :key="st" class="mt-2" :open="st === 'marked' && list.length < 15">
        <summary class="cursor-pointer text-sm"><StatusPill :status="String(st)" /> {{ list.length }}</summary>
        <ul class="mt-2 space-y-2 text-sm">
          <li v-for="e in list" :key="e.rule + e.id" class="border-l-2 border-ink/10 pl-3">
            <a class="mono" :href="href('packs', pack, 'rules', e.rule)">{{ e.rule }}</a>#<code class="mono">{{ e.id }}</code>
            <div v-if="e.when" class="text-xs text-ink/70">when <code class="mono">{{ e.when }}</code></div>
            <div v-if="e.reason" class="text-xs text-ink/60">{{ e.reason }}</div>
          </li>
        </ul>
      </details>
    </section>
    <section class="card p-4">
      <h3 class="text-lg">Lint</h3>
      <p class="text-sm" :class="errors.length ? 'text-violation' : 'text-compliant'">
        {{ errors.length }} error(s), {{ warnings.length }} warning(s){{ errors.length ? '' : ': OK' }}
      </p>
      <ul class="mt-2 space-y-1 text-xs">
        <li v-for="(i, n) in rep.lint" :key="n">
          <span :class="i.severity === 'error' ? 'text-violation' : 'text-escalate'">[{{ i.code }}] {{ i.severity }}</span>
          <code class="mono ml-1 text-ink/60">{{ [i.file, i.rule_id].filter(Boolean).join(': ') }}</code>
          {{ i.message }}
        </li>
      </ul>
    </section>
  </div>
</template>
