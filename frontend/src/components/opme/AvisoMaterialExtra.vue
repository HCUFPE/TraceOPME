<template>
  <!--
    v18.66 — a peça bipada NÃO é a que a farmácia dispensou para este paciente.

    O código de barras identifica o produto, não a peça: o sistema tinha 20 iguais
    e escolhia uma calado. Agora mostra o que achou e deixa quem está com o
    material na mão decidir. Material extra continua valendo — é o fluxo de
    urgência da hemodinâmica —, só deixa de ser invisível.

    Enter não confirma: a próxima leitura do leitor não pode confirmar sozinha.
  -->
  <div id="aviso-extra" class="confirmacao-bip escolha" role="alertdialog" aria-modal="true">
    <div class="confirmacao-bip-janela" style="text-align:left">
      <div class="confirmacao-bip-icone">!</div>
      <h2>{{ aviso.titulo }}</h2>
      <p class="confirmacao-bip-produto" style="text-align:center">
        <span class="mono">AGHU {{ aviso.escolhido?.aghu }}</span> · {{ aviso.escolhido?.material }}</p>

      <table style="margin:.6rem 0">
        <tbody>
          <tr style="background:var(--amarelo-claro)">
            <th style="width:12rem">O sistema pegou</th>
            <td>lote <b class="mono">{{ aviso.escolhido?.lote }}</b> · val. <b>{{ aviso.escolhido?.validade }}</b><br>
              <span class="pequeno">da prateleira da {{ aviso.escolhido?.farmacia_rotulo || 'farmácia' }}</span></td>
          </tr>
          <tr v-if="aviso.na_sala?.length">
            <th>A farmácia mandou</th>
            <td>
              <div v-for="p in aviso.na_sala" :key="p.id_unidade">
                lote <b class="mono">{{ p.lote }}</b> · val. <b>{{ p.validade }}</b>
                <span class="pequeno suave"> — está na sala, para este paciente</span>
              </div>
            </td>
          </tr>
          <tr v-if="aviso.ja_usadas?.length">
            <th>Já registrado</th>
            <td>
              <div v-for="p in aviso.ja_usadas" :key="p.id_unidade">
                lote <b class="mono">{{ p.lote }}</b> · val. <b>{{ p.validade }}</b>
                <span class="pequeno suave"> — já usado neste paciente</span>
              </div>
            </td>
          </tr>
        </tbody>
      </table>

      <p style="margin:.4rem 0">{{ aviso.mensagem }}</p>

      <p v-if="aviso.precisa_motivo" style="margin:.6rem 0 .2rem">
        <label for="extra-motivo"><strong>Por que o material veio da outra farmácia?</strong></label>
        <input id="extra-motivo" v-model="motivo" type="text" class="campo" style="width:100%"
               placeholder="ex.: acabou na hemodinâmica, peguei no bloco" data-sem-foco="1">
      </p>

      <div class="linha-botoes" style="justify-content:flex-end;margin-top:.8rem">
        <button type="button" class="botao secundario" data-sem-foco="1" @click="$emit('cancelar')">
          Cancelar — vou bipar a peça certa</button>
        <button type="button" class="botao" id="aviso-extra-confirmar" data-sem-foco="1"
                :disabled="enviando || (aviso.precisa_motivo && motivo.trim().length < 5)"
                @click="$emit('confirmar', motivo)">
          Confirmo: é material extra</button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue';

withDefaults(defineProps<{ aviso: any; enviando?: boolean }>(), { enviando: false });
defineEmits<{ (e: 'confirmar', motivo: string): void; (e: 'cancelar'): void }>();
const motivo = ref('');
</script>
