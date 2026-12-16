<template>
  <div class="pilha-notificacoes nao-imprimir" aria-live="polite">
    <!-- v18.61: o navegador só deixa tocar som depois de um clique na página.
         Enquanto isso não acontece, o aviso fica aqui, clicável. -->
    <button v-if="mostrarControles && somLigado && travado" type="button" class="chip-notificacao destravar"
            data-sem-foco="1" @click="ativar">
      🔕 Clique para ativar o aviso sonoro
    </button>

    <TransitionGroup name="notif">
      <div v-for="n in notificacoes.itens" :key="n.id" class="notificacao" role="status">
        <div class="notificacao-corpo">
          <strong>{{ n.titulo }}</strong>
          <span>{{ n.texto }}</span>
          <a v-if="n.link" :href="n.link" class="notificacao-link" data-sem-foco="1"
             @click="notificacoes.fechar(n.id)">Ver pedidos</a>
        </div>
        <button type="button" class="notificacao-x" title="Fechar" data-sem-foco="1"
                @click="notificacoes.fechar(n.id)">×</button>
      </div>
    </TransitionGroup>

    <details v-if="mostrarControles" class="chip-notificacao ajustes">
      <summary data-sem-foco="1">{{ somLigado || vozLigada ? '🔔' : '🔕' }} Avisos</summary>
      <label><input type="checkbox" :checked="somLigado" @change="trocarSom"> Tocar um som</label>
      <label><input type="checkbox" :checked="vozLigada" @change="trocarVoz"> Falar a sala e o prontuário</label>
      <button type="button" class="link-botao" data-sem-foco="1" @click="testar">testar</button>
    </details>
  </div>
</template>

<script setup lang="ts">
import { useNotificacaoStore } from '../../stores/notificacoes';
import { definirSom, definirVoz, destravar, falar, somLigado, tocar, travado, vozLigada }
  from '../../composables/alertaSonoro';

defineProps<{ mostrarControles: boolean }>();
const notificacoes = useNotificacaoStore();

function ativar() { destravar(); tocar(); }
function trocarSom(e: Event) { definirSom((e.target as HTMLInputElement).checked); }
function trocarVoz(e: Event) { definirVoz((e.target as HTMLInputElement).checked); }
function testar() {
  destravar();
  tocar();
  falar('Nova solicitação. Sala 3. Prontuário 1 2 3 4.');
  notificacoes.mostrar({ titulo: 'Teste de aviso', texto: 'É assim que a solicitação nova vai aparecer.' });
}
</script>

<style>
.pilha-notificacoes {
  position: fixed; right: 1rem; bottom: 1rem; z-index: 60;
  display: flex; flex-direction: column; align-items: flex-end; gap: .5rem;
  max-width: min(23rem, calc(100vw - 2rem)); pointer-events: none;
}
.pilha-notificacoes > * { pointer-events: auto; }
.notificacao {
  display: flex; gap: .5rem; align-items: flex-start; width: 100%;
  background: #0f3d33; color: #fff; border-radius: 10px; padding: .7rem .8rem;
  box-shadow: 0 6px 20px rgba(0, 0, 0, .25); border-left: 5px solid #f0b429;
}
.notificacao-corpo { display: flex; flex-direction: column; gap: .15rem; flex: 1; min-width: 0; }
.notificacao-corpo strong { font-size: .95rem; }
.notificacao-corpo span { font-size: .88rem; opacity: .92; overflow-wrap: anywhere; }
.pilha-notificacoes .notificacao .notificacao-link { color: #ffe9a8; font-weight: 700; font-size: .85rem; margin-top: .2rem; }
.notificacao-x { background: none; border: 0; color: #fff; opacity: .6; cursor: pointer;
                 font-size: 1.2rem; line-height: 1; padding: 0 .1rem; }
.notificacao-x:hover { opacity: 1; }
.chip-notificacao {
  background: #fff; border: 1px solid var(--borda, #d7dee6); border-radius: 999px;
  padding: .3rem .7rem; font-size: .82rem; box-shadow: 0 2px 8px rgba(0, 0, 0, .12); cursor: pointer;
}
.chip-notificacao.destravar { background: #fff7e0; border-color: #f0b429; font-weight: 600; }
.chip-notificacao.ajustes[open] { border-radius: 12px; display: flex; flex-direction: column;
                                  gap: .35rem; align-items: flex-start; padding: .5rem .8rem; }
.chip-notificacao summary { list-style: none; cursor: pointer; }
.chip-notificacao summary::-webkit-details-marker { display: none; }
.chip-notificacao summary::marker { content: ''; }
.chip-notificacao label { display: flex; align-items: center; gap: .35rem; white-space: nowrap; }
.notif-enter-active, .notif-leave-active { transition: opacity .2s ease, transform .2s ease; }
.notif-enter-from, .notif-leave-to { opacity: 0; transform: translateX(1rem); }
@media print { .pilha-notificacoes { display: none; } }
</style>
