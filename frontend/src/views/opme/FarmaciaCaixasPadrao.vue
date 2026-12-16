<template>
  <div>
    <div class="cabecalho-pagina">
      <div>
        <h1>Caixas padrão</h1>
        <p>As listas que aparecem na tela de lançamento. Mudou a cota, entrou material novo
           ou saiu um código — altere aqui; não precisa de versão nova do sistema.</p>
      </div>
      <div class="acoes">
        <a class="botao secundario" href="/farmacia/caixa-padrao">Lançar quantidades</a>
        <a class="botao secundario" href="/farmacia">Voltar</a>
      </div>
    </div>

    <div class="cartao abas-caixa">
      <a v-for="c in d.caixas" :key="c.id_caixa"
         :class="['botao', 'pequeno', c.id_caixa === d.caixa?.id_caixa ? '' : 'secundario']"
         :href="`/farmacia/caixas-padrao?id_caixa=${c.id_caixa}`">
        {{ c.nome }} ({{ c.total_itens }})<template v-if="!c.ativa"> · inativa</template></a>
      <details class="nova-caixa">
        <summary class="botao pequeno secundario">+ nova caixa</summary>
        <form method="post" action="/farmacia/caixas-padrao/salvar" class="linha-form">
          <input type="text" name="nome" placeholder="Nome da caixa padrão" required>
          <button class="botao pequeno">Criar</button>
        </form>
      </details>
    </div>

    <div v-if="!d.caixa" class="cartao"><p class="vazio">Nenhuma caixa padrão cadastrada.</p></div>

    <template v-else>
      <div class="cartao">
        <h2 style="margin-top:0">Incluir item em “{{ d.caixa.nome }}”</h2>
        <form method="post" action="/farmacia/caixas-padrao/item" class="linha-form">
          <input type="hidden" name="id_caixa" :value="d.caixa.id_caixa">
          <input class="c-cod" type="text" name="codigo_aghu" placeholder="Código AGHU" inputmode="numeric" required>
          <input class="c-desc" type="text" name="descricao" placeholder="Descrição do material" required>
          <input class="c-cota" type="number" name="cota" placeholder="Cota" min="0" step="1">
          <select class="c-grupo" name="grupo"><option v-for="g in d.grupos" :key="g" :value="g">{{ g }}</option></select>
          <span class="c-fim">
            <label class="marcar"><input type="checkbox" name="controlado" value="1"> controlado</label>
            <button class="botao pequeno">Incluir</button>
          </span>
        </form>
      </div>

      <div class="cartao">
        <h2 style="margin-top:0">{{ d.itens.length }} item(ns)</h2>
        <p class="pequeno suave">Altere na própria linha e clique em salvar. “Retirar” tira o item
           das telas sem apagar o que já foi lançado em pacientes anteriores.</p>
        <div class="cabecalho-itens pequeno suave">
          <span class="c-cod">AGHU</span><span class="c-desc">Material</span>
          <span class="c-cota">Cota</span><span class="c-grupo">Grupo</span><span class="c-fim">Controlado</span>
        </div>
        <form v-for="i in d.itens" :key="i.id_item" method="post"
              action="/farmacia/caixas-padrao/item" class="linha-item">
          <input type="hidden" name="id_caixa" :value="d.caixa.id_caixa">
          <input type="hidden" name="id_item" :value="i.id_item">
          <input class="c-cod mono" type="text" name="codigo_aghu" :defaultValue="i.codigo_aghu">
          <input class="c-desc" type="text" name="descricao" :defaultValue="i.descricao">
          <input class="c-cota" type="number" name="cota" :defaultValue="i.cota" min="0" step="1">
          <select class="c-grupo" name="grupo">
            <option v-for="g in d.grupos" :key="g" :value="g" :selected="g === i.grupo">{{ g }}</option>
          </select>
          <span class="c-fim">
            <label class="marcar"><input type="checkbox" name="controlado" value="1" :checked="!!i.controlado"></label>
            <button class="botao pequeno secundario">salvar</button>
            <button class="link-botao" name="acao" value="excluir"
                    :data-confirmar="`Retirar ${i.descricao} desta caixa padrão?`">retirar</button>
          </span>
        </form>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
defineProps<{ d: any }>();
</script>

<style scoped>
/* v18.59: 58 itens numa tela — as linhas têm que alinhar em colunas, senão
   vira um muro. Larguras fixas nos campos e o mesmo cabeçalho por cima. */
.cabecalho-itens, .linha-item { display: flex; gap: .4rem; align-items: center; }
.cabecalho-itens { padding: .4rem .5rem; font-weight: 700; text-transform: uppercase;
                   letter-spacing: .03em; }
.c-cod { flex: 0 0 7rem; }
.c-desc { flex: 1 1 14rem; min-width: 0; }
.c-cota { flex: 0 0 4.5rem; text-align: right; }
.c-grupo { flex: 0 0 9rem; }
.c-fim { flex: 0 0 auto; display: inline-flex; align-items: center; gap: .45rem; }
.abas-caixa { display: flex; gap: .4rem; flex-wrap: wrap; align-items: center; }
.nova-caixa summary { list-style: none; cursor: pointer; }
.nova-caixa summary::-webkit-details-marker { display: none; }
.linha-form { display: flex; gap: .4rem; flex-wrap: wrap; align-items: center; margin-top: .5rem; }
.linha-item { flex-wrap: wrap; padding: .35rem .5rem;
              border-top: 1px solid var(--borda, #e3e8ee); }
.marcar { display: inline-flex; align-items: center; gap: .3rem; font-size: .85rem; white-space: nowrap; }
.num { text-align: right; }
</style>
