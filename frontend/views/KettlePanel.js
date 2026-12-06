(function (global) {
  const { defineComponent, ref, onMounted } = Vue;

  global.KettlePanel = defineComponent({
    template: `
      <div class="panel-page">
        <h2 style="margin-top:0">分散釜与投料</h2>
        <p class="lot-meta">未对中禁止记湿重；双路投料须分通道登记；溶剂阀断禁开研磨计时。</p>
        <div class="panel-grid">
          <div class="panel-card" v-for="k in kettles" :key="k.kettle_no">
            <h3>{{ k.label }}（{{ k.kettle_no }}）</h3>
            <div class="tag-row">
              <span class="tag" :class="k.aligned ? 'ok' : 'warn'">对中 {{ k.aligned ? '是' : '否' }}</span>
              <span class="tag" :class="k.solvent_valve_ok ? 'ok' : 'warn'">溶剂阀</span>
              <span class="tag" :class="k.wash_complete ? 'ok' : 'warn'">清洗</span>
            </div>
            <p class="lot-meta">占用批次 {{ k.occupied_lot_id || '空闲' }}</p>
            <div class="field">
              <label>批次 ID</label>
              <input v-model.number="feed.lot_id" type="number" />
            </div>
            <div class="field">
              <label>通道</label>
              <select v-model="feed.channel">
                <option value="A">A 路</option>
                <option value="B">B 路</option>
              </select>
            </div>
            <div class="field">
              <label>湿重 g</label>
              <input v-model.number="feed.wet_weight_g" type="number" step="0.1" />
            </div>
            <div class="field">
              <label>溶剂减重 g</label>
              <input v-model.number="feed.solvent_reduction_g" type="number" step="0.1" />
            </div>
            <button class="btn primary" @click="submitFeed(k.kettle_no)">登记投料</button>
            <button class="btn" style="margin-left:6px" @click="completeWash(k.kettle_no)">标记清洗完成</button>
          </div>
        </div>
        <p v-if="message" class="error-banner" style="margin-top:1rem">{{ message }}</p>
      </div>
    `,
    setup() {
      const kettles = ref([]);
      const message = ref("");
      const feed = ref({
        lot_id: 1,
        channel: "A",
        wet_weight_g: 120,
        solvent_reduction_g: 8,
        same_pen_aligned: true,
      });

      async function load() {
        const data = await InkApi.kettles();
        kettles.value = data.kettles || [];
      }

      async function submitFeed(kettleNo) {
        message.value = "";
        try {
          await InkApi.feed(kettleNo, feed.value);
          message.value = "釜 " + kettleNo + " 投料已登记";
          await load();
        } catch (e) {
          message.value = e.message;
        }
      }

      async function completeWash(kettleNo) {
        try {
          await InkApi.washComplete(kettleNo);
          message.value = "釜 " + kettleNo + " 清洗完成";
          await load();
        } catch (e) {
          message.value = e.message;
        }
      }

      onMounted(load);
      return { kettles, feed, submitFeed, completeWash, message };
    },
  });
})(window);