(function (global) {
  const { defineComponent, ref, onMounted } = Vue;

  global.KettlePanel = defineComponent({
    template: `
      <div class="panel-page">
        <h2 style="margin-top:0">分散釜与投料</h2>
        <p class="lot-meta">未对中禁止记湿重；同釜号双路抢登记只留一行正式投料，败者仅入影子占位簿；溶剂阀断禁开研磨计时。</p>
        <div class="panel-grid">
          <div class="panel-card" v-for="k in kettles" :key="k.kettle_no">
            <h3>{{ k.label }}（{{ k.kettle_no }}）</h3>
            <div class="tag-row">
              <span class="tag" :class="k.aligned ? 'ok' : 'warn'">对中 {{ k.aligned ? '是' : '否' }}</span>
              <span class="tag" :class="k.solvent_valve_ok ? 'ok' : 'warn'">溶剂阀</span>
              <span class="tag" :class="k.wash_complete ? 'ok' : 'warn'">清洗</span>
              <span class="tag" :class="k.occupied_lot_id ? 'warn' : 'ok'">占用 {{ k.occupied_lot_id || '空闲' }}</span>
            </div>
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

            <div class="feed-strip-block" style="margin-top:0.85rem">
              <h4 style="margin:0 0 0.35rem;font-size:0.92rem">一号釜登记条 · 正式投料</h4>
              <table class="table-mini" v-if="detailOf(k.kettle_no) && detailOf(k.kettle_no).recent_feeds && detailOf(k.kettle_no).recent_feeds.length">
                <tr v-for="f in detailOf(k.kettle_no).recent_feeds" :key="'official-' + f.id">
                  <td><span class="tag ok">正式</span> {{ f.channel }} 路</td>
                  <td>{{ f.wet_weight_g }}g 湿重</td>
                  <td>{{ f.solvent_reduction_g }}g 溶剂</td>
                  <td class="lot-meta">{{ f.recorded_at }}</td>
                </tr>
              </table>
              <p v-else class="empty-hint" style="margin:0.25rem 0">暂无正式投料登记</p>

              <template v-if="detailOf(k.kettle_no) && detailOf(k.kettle_no).shadow_placeholders && detailOf(k.kettle_no).shadow_placeholders.length">
                <h4 style="margin:0.6rem 0 0.35rem;font-size:0.92rem">影子占位簿 · 非正式（不得入账/排产）</h4>
                <table class="table-mini">
                  <tr v-for="f in detailOf(k.kettle_no).shadow_placeholders" :key="'shadow-' + f.id" style="opacity:0.72">
                    <td><span class="tag warn">影子</span> {{ f.channel }} 路</td>
                    <td>{{ f.wet_weight_g }}g</td>
                    <td class="lot-meta">{{ f.status }}</td>
                  </tr>
                </table>
              </template>
            </div>
          </div>
        </div>
        <p v-if="message" class="error-banner" style="margin-top:1rem">{{ message }}</p>
      </div>
    `,
    setup() {
      const kettles = ref([]);
      const details = ref({});
      const message = ref("");
      const feed = ref({
        lot_id: 1,
        channel: "A",
        wet_weight_g: 120,
        solvent_reduction_g: 8,
        same_pen_aligned: true,
      });

      function detailOf(kettleNo) {
        return details.value[kettleNo] || null;
      }

      async function loadDetails() {
        const map = {};
        await Promise.all(
          kettles.value.map(async (k) => {
            try {
              map[k.kettle_no] = await InkApi.kettle(k.kettle_no);
            } catch (e) {
              map[k.kettle_no] = null;
            }
          })
        );
        details.value = map;
      }

      async function load() {
        const data = await InkApi.kettles();
        kettles.value = data.kettles || [];
        await loadDetails();
      }

      async function submitFeed(kettleNo) {
        message.value = "";
        try {
          const res = await InkApi.feed(kettleNo, feed.value);
          if (res && res.arbitration) {
            message.value = "釜 " + kettleNo + " 投料已登记为唯一正式行（" + res.feed_id + "）";
          } else {
            message.value = "釜 " + kettleNo + " 投料已登记";
          }
          await load();
        } catch (e) {
          message.value = e.message;
          await loadDetails();
        }
      }

      async function completeWash(kettleNo) {
        try {
          await InkApi.washComplete(kettleNo);
          message.value = "釜 " + kettleNo + " 清洗完成，认领回合已关闭";
          await load();
        } catch (e) {
          message.value = e.message;
        }
      }

      onMounted(load);
      return { kettles, details, detailOf, feed, submitFeed, completeWash, message };
    },
  });
})(window);
