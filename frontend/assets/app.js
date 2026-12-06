const { createApp, ref, reactive, computed, onMounted, watch } = Vue;

function formatHue(h) {
  if (!h || h.l == null) return "未录色相";
  return "L" + h.l.toFixed(1) + " a" + h.a.toFixed(1) + " b" + h.b.toFixed(1);
}

function columnAccent(name) {
  const map = {
    研磨中: "warn",
    待色样比对: "trial",
    已锁定配方: "ok",
    可调度: "ok",
  };
  return map[name] || "";
}

const LoginView = {
  props: ["error"],
  emits: ["login"],
  template: `
    <div class="login-page">
      <div class="login-card">
        <h1>油墨研磨配色台</h1>
        <p>看板调度 · 色样比对 · 研磨投料</p>
        <div v-if="error" class="error-banner">{{ error }}</div>
        <form @submit.prevent="submit">
          <div class="field">
            <label>账号</label>
            <input v-model="username" autocomplete="username" required />
          </div>
          <div class="field">
            <label>密码</label>
            <input v-model="password" type="password" autocomplete="current-password" required />
          </div>
          <button class="btn primary" type="submit" style="width:100%;margin-top:0.75rem">进入看板</button>
        </form>
      </div>
    </div>
  `,
  setup(props, { emit }) {
    const username = ref("mixer01");
    const password = ref("mixer01");
    function submit() {
      emit("login", { username: username.value, password: password.value });
    }
    return { username, password, submit };
  },
};

const LotDrawer = {
  props: ["lot", "busy"],
  emits: ["advance", "fineness", "viscosity", "stamp", "refresh"],
  template: `
    <aside class="drawer" v-if="lot">
      <h2>{{ lot.lot_code }} · {{ lot.hue_name }}</h2>
      <div class="stats-rail">
        <div class="stat-chip"><strong>{{ lot.board_column }}</strong>当前栏</div>
        <div class="stat-chip"><strong>{{ lot.kettle_no || '—' }}</strong>釜号</div>
        <div class="stat-chip"><strong>{{ formatHue(lot.hue) }}</strong>色相</div>
      </div>
      <div class="drawer-section">
        <h3>质检戳</h3>
        <div class="tag-row">
          <span class="tag" :class="lot.fineness_pass ? 'ok' : 'warn'">细度</span>
          <span class="tag" :class="lot.viscosity_pass ? 'ok' : 'warn'">粘度</span>
          <span class="tag" :class="lot.swatch_compared ? 'ok' : 'warn'">色样</span>
          <span class="tag" :class="lot.release_stamped ? 'ok' : 'warn'">双戳</span>
        </div>
        <p class="lot-meta">Hegman {{ lot.fineness_hegman ?? '—' }} · 试磨 {{ lot.trial_batch ? '是' : '否' }}</p>
      </div>
      <div class="drawer-section">
        <h3>细度录入</h3>
        <div class="field">
          <label>Hegman 读数</label>
          <input type="number" step="0.1" v-model.number="hegman" min="0" max="15" />
        </div>
        <button class="btn" :disabled="busy" @click="$emit('fineness', hegman)">保存细度</button>
      </div>
      <div class="drawer-section">
        <h3>粘度录入</h3>
        <div class="field">
          <label>粘度 cP</label>
          <input type="number" v-model.number="visc" step="0.1" />
        </div>
        <label class="lot-meta"><input type="checkbox" v-model="instrumentOnline" /> 粘度计在线</label>
        <button class="btn" :disabled="busy" style="margin-top:6px" @click="emitVisc">提交粘度</button>
      </div>
      <div class="drawer-section">
        <h3>流转</h3>
        <button class="btn primary" :disabled="busy" @click="$emit('advance')">移入下一栏</button>
        <button class="btn" :disabled="busy" style="margin-left:6px" @click="$emit('stamp')">落双戳</button>
        <button class="btn" :disabled="busy" style="margin-left:6px" @click="$emit('refresh')">刷新</button>
      </div>
      <div class="drawer-section" v-if="lot.recent_feeds && lot.recent_feeds.length">
        <h3>最近投料 · 正式</h3>
        <table class="table-mini">
          <tr v-for="f in lot.recent_feeds" :key="f.id">
            <td><span class="tag ok">正式</span> {{ f.channel }} 路</td>
            <td>{{ f.wet_weight_g }}g</td>
            <td>{{ f.solvent_reduction_g }}g 溶剂</td>
          </tr>
        </table>
      </div>
      <div class="drawer-section" v-if="lot.recent_shadow_feeds && lot.recent_shadow_feeds.length">
        <h3>影子占位 · 非正式投料</h3>
        <table class="table-mini">
          <tr v-for="f in lot.recent_shadow_feeds" :key="'shadow-' + f.id" style="opacity:0.72">
            <td><span class="tag warn">影子</span> {{ f.channel }} 路</td>
            <td>{{ f.wet_weight_g }}g</td>
            <td>{{ f.status }}</td>
          </tr>
        </table>
        <p class="lot-meta">影子占位仅留痕，不得当作正式投料或调度排产依据。</p>
      </div>
    </aside>
    <aside class="drawer" v-else>
      <p class="empty-hint">点击卡片打开批次详情抽屉</p>
    </aside>
  `,
  setup(props, { emit }) {
    const hegman = ref(7.0);
    const visc = ref(28);
    const instrumentOnline = ref(true);
    watch(
      () => props.lot,
      (l) => {
        if (l && l.fineness_hegman != null) hegman.value = l.fineness_hegman;
      },
      { immediate: true }
    );
    function emitVisc() {
      emit("viscosity", {
        reading_cp: visc.value,
        instrument_online: instrumentOnline.value,
        eye_substitute_flag: false,
      });
    }
    return { hegman, visc, instrumentOnline, emitVisc, formatHue };
  },
};

const MotionCard = {
  props: ["card", "selected"],
  emits: ["select", "advance"],
  template: `
    <div class="lot-card" :class="{ selected }" @click="$emit('select')">
      <h3>{{ card.lot_code }}</h3>
      <div class="lot-meta">{{ card.hue_name }} · 釜 {{ card.kettle_no || '未绑定' }}</div>
      <div class="tag-row">
        <span class="tag" :class="columnAccent(card.board_column)">{{ card.board_column }}</span>
        <span v-if="card.trial_batch" class="tag trial">试磨</span>
        <span v-if="card.formula_locked" class="tag ok">已锁配方</span>
      </div>
      <div class="card-actions" @click.stop>
        <button class="btn primary" @click="$emit('advance')">移入下一栏</button>
      </div>
    </div>
  `,
  setup() {
    return { columnAccent };
  },
};

const KanbanBoard = {
  components: { LotDrawer, MotionCard },
  props: ["columns", "selectedId", "selectedLot", "busy", "summary"],
  emits: ["select", "advance", "fineness", "viscosity", "stamp", "refresh", "create"],
  template: `
    <div class="main-area">
      <div class="kanban-wrap">
        <div class="stats-rail" style="max-width:520px">
          <div class="stat-chip" v-for="s in summary.columns" :key="s.name">
            <strong>{{ s.count }}</strong>{{ s.name }}
          </div>
        </div>
        <div class="kanban">
          <div class="column" v-for="col in columns" :key="col.name">
            <div class="column-head">
              <h2>{{ col.name }}</h2>
              <span class="column-count">{{ col.count }}</span>
            </div>
            <div class="column-body">
              <motion-card
                v-for="card in col.cards"
                :key="card.id"
                :card="card"
                :selected="card.id === selectedId"
                @select="$emit('select', card.id)"
                @advance="$emit('advance', card.id)"
              />
              <p v-if="!col.cards.length" class="empty-hint">暂无卡片</p>
            </div>
          </div>
        </div>
        <div style="margin-top:0.75rem">
          <button class="btn primary" @click="$emit('create')">新建研磨批次</button>
        </div>
      </div>
      <lot-drawer
        :lot="selectedLot"
        :busy="busy"
        @advance="$emit('advance', selectedId)"
        @fineness="(v) => $emit('fineness', selectedId, v)"
        @viscosity="(p) => $emit('viscosity', selectedId, p)"
        @stamp="$emit('stamp', selectedId)"
        @refresh="$emit('refresh', selectedId)"
      />
    </div>
  `,
};

createApp({
  components: {
    LoginView,
    KanbanBoard,
    KettlePanel: window.KettlePanel,
    LabPanel: window.LabPanel,
    DispatchPanel: window.DispatchPanel,
  },
  setup() {
    const authed = ref(false);
    const user = ref(null);
    const loginError = ref("");
    const tab = ref("board");
    const columns = ref([]);
    const selectedId = ref(null);
    const selectedLot = ref(null);
    const busy = ref(false);
    const summary = ref({ columns: [] });
    const createForm = reactive({
      open: false,
      lot_code: "",
      hue_name: "",
      kettle_no: 1,
      trial_batch: false,
    });

    async function tryRestore() {
      if (!InkApi.getToken()) return;
      try {
        user.value = await InkApi.me();
        authed.value = true;
        await refreshBoard();
      } catch (e) {
        InkApi.setToken("");
      }
    }

    async function doLogin(creds) {
      loginError.value = "";
      try {
        const res = await InkApi.login(creds.username, creds.password);
        InkApi.setToken(res.token);
        user.value = res.user;
        authed.value = true;
        await refreshBoard();
      } catch (e) {
        loginError.value = e.message || "登录失败";
      }
    }

    async function logout() {
      try {
        await InkApi.logout();
      } catch (e) {
        /* ignore */
      }
      InkApi.setToken("");
      authed.value = false;
      user.value = null;
    }

    async function refreshBoard() {
      const data = await InkApi.board();
      columns.value = data.columns || [];
      try {
        summary.value = await InkApi.reportSummary();
      } catch (e) {
        summary.value = { columns: data.stats || [] };
      }
      if (selectedId.value) {
        selectedLot.value = await InkApi.lot(selectedId.value);
      }
    }

    async function selectLot(id) {
      selectedId.value = id;
      selectedLot.value = await InkApi.lot(id);
    }

    async function advanceLot(id) {
      if (!id) return;
      busy.value = true;
      try {
        await InkApi.advanceLot(id);
        await refreshBoard();
        if (selectedId.value === id) selectedLot.value = await InkApi.lot(id);
      } catch (e) {
        alert(e.message);
      } finally {
        busy.value = false;
      }
    }

    async function saveFineness(id, hegman) {
      busy.value = true;
      try {
        await InkApi.fineness(id, hegman);
        await refreshBoard();
        selectedLot.value = await InkApi.lot(id);
      } catch (e) {
        alert(e.message);
      } finally {
        busy.value = false;
      }
    }

    async function saveViscosity(id, payload) {
      busy.value = true;
      try {
        await InkApi.viscosity(Object.assign({ lot_id: id }, payload));
        await refreshBoard();
        selectedLot.value = await InkApi.lot(id);
      } catch (e) {
        alert(e.message);
      } finally {
        busy.value = false;
      }
    }

    async function stampLot(id) {
      busy.value = true;
      try {
        await InkApi.releaseStamp(id);
        await refreshBoard();
        selectedLot.value = await InkApi.lot(id);
      } catch (e) {
        alert(e.message);
      } finally {
        busy.value = false;
      }
    }

    async function createLot() {
      const code = prompt("批号", "IG-" + Date.now().toString().slice(-6));
      if (!code) return;
      const hue = prompt("色相名称", "琥珀金");
      if (!hue) return;
      busy.value = true;
      try {
        const lot = await InkApi.createLot({
          lot_code: code,
          hue_name: hue,
          kettle_no: 1,
          trial_batch: false,
          notes: "",
        });
        await refreshBoard();
        await selectLot(lot.id);
      } catch (e) {
        alert(e.message);
      } finally {
        busy.value = false;
      }
    }

    onMounted(tryRestore);

    const displayName = computed(() => (user.value ? user.value.display_name : ""));

    return {
      authed,
      user,
      loginError,
      tab,
      columns,
      selectedId,
      selectedLot,
      busy,
      summary,
      doLogin,
      logout,
      refreshBoard,
      selectLot,
      advanceLot,
      saveFineness,
      saveViscosity,
      stampLot,
      createLot,
      displayName,
    };
  },
  template: `
    <login-view v-if="!authed" :error="loginError" @login="doLogin" />
    <div class="shell" v-else>
      <header class="topbar">
        <div class="brand">
          <div class="brand-mark"></div>
          <div>
            <h1>油墨研磨配色台</h1>
            <small>操作员 {{ displayName }}</small>
          </div>
        </div>
        <div class="topbar-actions">
          <button class="btn" @click="refreshBoard">刷新看板</button>
          <button class="btn danger" @click="logout">退出</button>
        </div>
      </header>
      <nav class="tab-nav">
        <button class="tab-btn" :class="{ active: tab === 'board' }" @click="tab='board'">研磨看板</button>
        <button class="tab-btn" :class="{ active: tab === 'kettle' }" @click="tab='kettle'">分散釜</button>
        <button class="tab-btn" :class="{ active: tab === 'lab' }" @click="tab='lab'">色样实验室</button>
        <button class="tab-btn" :class="{ active: tab === 'dispatch' }" @click="tab='dispatch'">调度队列</button>
      </nav>
      <kanban-board
        v-if="tab === 'board'"
        :columns="columns"
        :selected-id="selectedId"
        :selected-lot="selectedLot"
        :busy="busy"
        :summary="summary"
        @select="selectLot"
        @advance="advanceLot"
        @fineness="saveFineness"
        @viscosity="saveViscosity"
        @stamp="stampLot"
        @refresh="selectLot"
        @create="createLot"
      />
      <kettle-panel v-else-if="tab === 'kettle'" />
      <lab-panel v-else-if="tab === 'lab'" />
      <dispatch-panel v-else-if="tab === 'dispatch'" />
    </div>
  `,
}).mount("#app");