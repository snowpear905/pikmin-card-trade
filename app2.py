import streamlit as st
import pandas as pd
import time
import random
import threading

# 頁面設定
st.set_page_config(page_title="皮克敏快閃店 小卡交換", page_icon="🌱", layout="centered")

CARD_LIST = [
    "🔴 紅皮克敏",
    "🔵 藍皮克敏",
    "🟡 黃皮克敏",
    "🟣 紫皮克敏",
]
TIME_SLOTS = ["14:00 - 15:00", "15:00 - 16:00", "16:00 - 17:00"]

CONFIRM_SECONDS = 60   # 第 1 階段：1 分鐘確認出發
MEETUP_SECONDS = 300   # 第 2 階段：5 分鐘現場面交

# 預設帳號自動行為設定（隱藏於後端，前台顯示為一般使用者）
BOT_AUTO_CONFIRM_IDS = {"U002", "U003", "U004", "U005"}
BOT_GHOST_IDS = {"U001"}


def create_initial_df():
    return pd.DataFrame([
        {"ID": "U001", "代號": "小明", "時段": "14:00 - 15:00", "持有清單": ["🔴 紅皮克敏"], "願望清單": ["🔵 藍皮克敏"], "卡況": "無明顯廠損", "狀態": "等待中"},
        {"ID": "U002", "代號": "小強", "時段": "14:00 - 15:00", "持有清單": ["🔴 紅皮克敏", "🟡 黃皮克敏"], "願望清單": ["🔵 藍皮克敏"], "卡況": "無明顯廠損", "狀態": "等待中"},
        {"ID": "U003", "代號": "小美", "時段": "14:00 - 15:00", "持有清單": ["🔴 紅皮克敏"], "願望清單": ["🟣 紫皮克敏"], "卡況": "無明顯廠損", "狀態": "等待中"},
        {"ID": "U004", "代號": "大偉", "時段": "14:00 - 15:00", "持有清單": ["🟣 紫皮克敏"], "願望清單": ["🟡 黃皮克敏"], "卡況": "無明顯廠損", "狀態": "等待中"},
        {"ID": "U005", "代號": "阿倫", "時段": "15:00 - 16:00", "持有清單": ["🟡 黃皮克敏"], "願望清單": ["🟣 紫皮克敏"], "卡況": "無明顯廠損", "狀態": "等待中"},
    ])


@st.cache_resource
def get_shared_store():
    return {
        "lock": threading.Lock(),
        "users_df": create_initial_df(),
        "user_id_counter": 6,
        "code_counter": 1,
        "active_matches": {},
        "user_to_match": {},
        "removed_log": [],
    }


store = get_shared_store()

if "step" not in st.session_state:
    st.session_state.step = "register"
if "current_user" not in st.session_state:
    st.session_state.current_user = {}
if "is_editing" not in st.session_state:
    st.session_state.is_editing = False
if "notice" not in st.session_state:
    st.session_state.notice = None


def safe_rerun_app():
    try:
        st.rerun(scope="app")
    except TypeError:
        st.rerun()


def upsert_user_to_pool(user, status="等待中"):
    df = store["users_df"]
    if user["id"] in df["ID"].values:
        idx = df.index[df["ID"] == user["id"]][0]
        df.at[idx, "代號"] = user["name"]
        df.at[idx, "時段"] = user["slot"]
        df.at[idx, "持有清單"] = list(user["have"])
        df.at[idx, "願望清單"] = list(user["want"])
        df.at[idx, "卡況"] = user["condition"]
        df.at[idx, "狀態"] = status
    else:
        new_row = pd.DataFrame([{
            "ID": user["id"],
            "代號": user["name"],
            "時段": user["slot"],
            "持有清單": list(user["have"]),
            "願望清單": list(user["want"]),
            "卡況": user["condition"],
            "狀態": status
        }])
        store["users_df"] = pd.concat([df, new_row], ignore_index=True)


def set_users_status(id_list, status):
    if not id_list:
        return
    df = store["users_df"]
    mask = df["ID"].isin(id_list)
    df.loc[mask, "狀態"] = status


def remove_users_by_ids(id_list, reason):
    if not id_list:
        return
    df = store["users_df"]
    removed_rows = df[df["ID"].isin(id_list)]
    for _, row in removed_rows.iterrows():
        store["removed_log"].append({
            "ID": row["ID"],
            "代號": row["代號"],
            "時段": row["時段"],
            "原因": reason
        })
    store["users_df"] = df[~df["ID"].isin(id_list)].reset_index(drop=True)


def pick_best_card(giver_have_list, receiver_want_list):
    for wanted in receiver_want_list:
        if wanted in giver_have_list:
            return wanted
    return None


def find_ttc_match(user):
    df = store["users_df"]
    pool = df[
        (df["時段"] == user["slot"]) &
        (df["狀態"] == "等待中") &
        (df["ID"] != user["id"])
    ].reset_index(drop=True)
    n = len(pool)

    # 1. 優先找「2人直接循環」
    for priority_idx, target_card in enumerate(user["want"], start=1):
        for i in range(n):
            u = pool.iloc[i]
            if target_card in u["持有清單"]:
                give_card = pick_best_card(user["have"], u["願望清單"])
                if give_card:
                    code = f"A{store['code_counter']:02d}"
                    store["code_counter"] += 1
                    pin = f"{random.randint(1000, 9999)}"
                    member_ids = [user["id"], u["ID"]]
                    member_names = {user["id"]: user["name"], u["ID"]: u["代號"]}
                    match_obj = {
                        "type": "2p",
                        "priority": priority_idx,
                        "code": code,
                        "pin": pin,
                        "phase": "confirming",
                        "phase_start_time": time.time(),
                        "extra_seconds": 0,
                        "confirmed_ids": set(),
                        "done_ids": set(),
                        "all_member_ids": member_ids,
                        "member_names": member_names,
                        "members": f"{user['name']} ⇄ {u['代號']}",
                        "detail": (
                            f"1. **{user['name']}** 將 {give_card} 交給 **{u['代號']}**\n"
                            f"2. **{u['代號']}** 將 {target_card} 交給 **{user['name']}**"
                        )
                    }
                    upsert_user_to_pool(user, status="配對鎖定中")
                    set_users_status(member_ids, "配對鎖定中")
                    store["active_matches"][code] = match_obj
                    for mid in member_ids:
                        store["user_to_match"][mid] = code
                    return match_obj

    # 2. 若無，找「3人 TTC 連鎖循環」
    for priority_idx, target_card in enumerate(user["want"], start=1):
        for i in range(n):
            u1 = pool.iloc[i]
            card_me_to_u1 = pick_best_card(user["have"], u1["願望清單"])
            if not card_me_to_u1:
                continue
            for j in range(n):
                if i == j:
                    continue
                u2 = pool.iloc[j]
                if target_card not in u2["持有清單"]:
                    continue
                card_u1_to_u2 = pick_best_card(u1["持有清單"], u2["願望清單"])
                if card_u1_to_u2:
                    code = f"B{store['code_counter']:02d}"
                    store["code_counter"] += 1
                    pin = f"{random.randint(1000, 9999)}"
                    member_ids = [user["id"], u1["ID"], u2["ID"]]
                    member_names = {user["id"]: user["name"], u1["ID"]: u1["代號"], u2["ID"]: u2["代號"]}
                    match_obj = {
                        "type": "3p",
                        "priority": priority_idx,
                        "code": code,
                        "pin": pin,
                        "phase": "confirming",
                        "phase_start_time": time.time(),
                        "extra_seconds": 0,
                        "confirmed_ids": set(),
                        "done_ids": set(),
                        "all_member_ids": member_ids,
                        "member_names": member_names,
                        "members": f"{user['name']} → {u1['代號']} → {u2['代號']} → {user['name']}",
                        "detail": (
                            f"1. **{user['name']}** 將 {card_me_to_u1} 交給 **{u1['代號']}**\n"
                            f"2. **{u1['代號']}** 將 {card_u1_to_u2} 交給 **{u2['代號']}**\n"
                            f"3. **{u2['代號']}** 將 {target_card} 交給 **{user['name']}**"
                        )
                    }
                    upsert_user_to_pool(user, status="配對鎖定中")
                    set_users_status(member_ids, "配對鎖定中")
                    store["active_matches"][code] = match_obj
                    for mid in member_ids:
                        store["user_to_match"][mid] = code
                    return match_obj

    return None


# --- 獨立在最外層的 Fragment（倒數框 + 所有操作按鈕一起每 3 秒同步更新） ---
@st.fragment(run_every="3s")
def render_countdown_and_actions(match_code, user_id, current_user):
    r = store["active_matches"].get(match_code)
    if (not r) or (store["user_to_match"].get(user_id) != match_code):
        safe_rerun_app()
        return

    with st.container(border=True):
        if r["phase"] == "confirming":
            elapsed = time.time() - r["phase_start_time"]
            remaining = max(0, int(CONFIRM_SECONDS - elapsed))
            mins, secs = divmod(remaining, 60)

            status_texts = [
                f"{r['member_names'][mid]}：{'✅ 已出發' if mid in r['confirmed_ids'] else '⏳ 未確認'}"
                for mid in r["all_member_ids"]
            ]
            st.markdown(f"**第 1 階段 — 確認出發：** {' ｜ '.join(status_texts)}")

            if remaining > 0:
                st.markdown(f"#### ⏱️ 確認出發倒數：**`{mins:02d}:{secs:02d}`**")
                st.progress(remaining / CONFIRM_SECONDS)
                st.caption("雙方皆按下「我已出發」後，才會進入 5 分鐘面交倒數。")
            else:
                if len(r["confirmed_ids"]) == 0:
                    with store["lock"]:
                        all_ids = r["all_member_ids"]
                        remove_users_by_ids(all_ids, reason="雙方皆未確認出發（逾時）")
                        store["active_matches"].pop(r["code"], None)
                        for mid in all_ids:
                            store["user_to_match"].pop(mid, None)
                    st.session_state.notice = "⏰ 1 分鐘確認時間已到！由於雙方皆未確認出發，本次配對已自動解散並移出名單。"
                    st.session_state.current_user = {}
                    st.session_state.step = "register"
                    safe_rerun_app()
                    return
                else:
                    st.error("#### ⏰ 1 分鐘確認時間已到！仍有夥伴未確認出發，請點擊下方按鈕移出未回應者並重新配對。")
        else:
            total_meetup = MEETUP_SECONDS + r["extra_seconds"]
            elapsed = time.time() - r["phase_start_time"]
            remaining = max(0, int(total_meetup - elapsed))
            mins, secs = divmod(remaining, 60)

            done_texts = [
                f"{r['member_names'][mid]}：{'✅ 已確認交換' if mid in r['done_ids'] else '⏳ 待確認'}"
                for mid in r["all_member_ids"]
            ]
            st.success("✅ 所有夥伴皆已確認出發！請前往 A 區交換站面交。")
            st.markdown(f"**第 2 階段 — 交換核銷：** {' ｜ '.join(done_texts)}")
            if remaining > 0:
                st.markdown(f"#### ⏱️ 現場面交倒數：**`{mins:02d}:{secs:02d}`**")
                st.progress(min(1.0, remaining / total_meetup))
                st.caption("（雙方皆按下「已完成交換」後，才會正式結案移出名單）")
            else:
                if len(r["done_ids"]) == 0:
                    with store["lock"]:
                        all_ids = r["all_member_ids"]
                        remove_users_by_ids(all_ids, reason="雙方皆未確認交換（逾時）")
                        store["active_matches"].pop(r["code"], None)
                        for mid in all_ids:
                            store["user_to_match"].pop(mid, None)
                    st.session_state.notice = "⏰ 現場面交時間已到！由於雙方皆未確認交換，本次配對已自動解散並移出名單。"
                    st.session_state.current_user = {}
                    st.session_state.step = "register"
                    safe_rerun_app()
                    return
                else:
                    st.error("#### ⏰ 現場面交時間已到！仍有夥伴未確認交換，請點擊下方按鈕移出未回應者並重新配對。")

    st.write("")
    if r["phase"] == "confirming":
        elapsed = time.time() - r["phase_start_time"]
        remaining = max(0, int(CONFIRM_SECONDS - elapsed))
        c1, c2 = st.columns(2)
        with c1:
            if user_id not in r["confirmed_ids"]:
                if st.button("🚶 我已出發前往交換區", type="primary", use_container_width=True):
                    with store["lock"]:
                        r["confirmed_ids"].add(user_id)
                        for mid in r["all_member_ids"]:
                            if mid in BOT_AUTO_CONFIRM_IDS:
                                r["confirmed_ids"].add(mid)
                        if set(r["all_member_ids"]).issubset(r["confirmed_ids"]):
                            r["phase"] = "meetup"
                            r["phase_start_time"] = time.time()
                    safe_rerun_app()
            else:
                st.button("✅ 你已確認出發（等待對方）", disabled=True, use_container_width=True)
        with c2:
            if remaining > 0:
                st.button(
                    f"⏳ 等待對方出發（剩 {remaining} 秒可重配）",
                    disabled=True,
                    use_container_width=True
                )
            else:
                if st.button("🔄 對方未出發，重新配對", type="primary", use_container_width=True):
                    with store["lock"]:
                        all_ids = r["all_member_ids"]
                        unconfirmed = [mid for mid in all_ids if mid not in r["confirmed_ids"]]
                        keep_ids = [mid for mid in all_ids if mid in r["confirmed_ids"]]
                        remove_users_by_ids(unconfirmed, reason="未確認出發（逾時）")
                        store["active_matches"].pop(r["code"], None)
                        for mid in all_ids:
                            store["user_to_match"].pop(mid, None)

                        set_users_status(keep_ids, "等待中")
                        if user_id in keep_ids:
                            new_match = find_ttc_match(current_user)
                            if new_match:
                                st.session_state.step = "matched"
                            else:
                                upsert_user_to_pool(current_user, status="等待中")
                                st.session_state.step = "waiting"
                        else:
                            st.session_state.notice = "因為你未確認出發，系統已將你移出名單；如需交換請重新登記。"
                            st.session_state.current_user = {}
                            st.session_state.step = "register"
                    safe_rerun_app()
    else:
        total_meetup = MEETUP_SECONDS + r["extra_seconds"]
        elapsed = time.time() - r["phase_start_time"]
        remaining = max(0, int(total_meetup - elapsed))

        c1, c2, c3 = st.columns(3)
        with c1:
            if user_id not in r["done_ids"]:
                if st.button("✅ 已完成交換", type="primary", use_container_width=True):
                    with store["lock"]:
                        r["done_ids"].add(user_id)
                        for mid in r["all_member_ids"]:
                            if mid in BOT_AUTO_CONFIRM_IDS:
                                r["done_ids"].add(mid)
                        if set(r["all_member_ids"]).issubset(r["done_ids"]):
                            all_ids = r["all_member_ids"]
                            remove_users_by_ids(all_ids, reason="已完成交換")
                            store["active_matches"].pop(r["code"], None)
                            for mid in all_ids:
                                store["user_to_match"].pop(mid, None)
                            st.session_state.current_user = {}
                            st.session_state.step = "done"
                    safe_rerun_app()
            else:
                st.button("⏳ 已確認（等對方）", disabled=True, use_container_width=True)
        with c2:
            if st.button("➕ 延長 2 分鐘", use_container_width=True):
                with store["lock"]:
                    r["extra_seconds"] += 120
                safe_rerun_app()
        with c3:
            if remaining > 0:
                st.button(f"⏳ 等待到場（剩 {remaining} 秒）", disabled=True, use_container_width=True)
            else:
                if st.button("🔄 對方未到場", type="primary", use_container_width=True):
                    with store["lock"]:
                        all_ids = r["all_member_ids"]
                        partner_ids = [mid for mid in all_ids if mid not in r["done_ids"]]
                        keep_ids = [mid for mid in all_ids if mid in r["done_ids"]]
                        remove_users_by_ids(partner_ids, reason="未到場（放鳥）")
                        store["active_matches"].pop(r["code"], None)
                        for mid in all_ids:
                            store["user_to_match"].pop(mid, None)

                        set_users_status(keep_ids, "等待中")
                        if user_id in keep_ids:
                            new_match = find_ttc_match(current_user)
                            if new_match:
                                st.session_state.step = "matched"
                            else:
                                upsert_user_to_pool(current_user, status="等待中")
                                st.session_state.step = "waiting"
                        else:
                            st.session_state.notice = "因為你未確認交換，系統已將你移出名單；如需交換請重新登記。"
                            st.session_state.current_user = {}
                            st.session_state.step = "register"
                    safe_rerun_app()


@st.fragment(run_every="3s")
def render_waiting_poller(user_id):
    if user_id and (user_id in store["user_to_match"]):
        st.session_state.step = "matched"
        safe_rerun_app()


def render_status_lookup():
    with st.expander("🔍 查詢我的目前狀態 / 恢復進度（輸入 ID 或暱稱）"):
        query = st.text_input("輸入你的 ID（例如 U006）或暱稱", key="status_query").strip()
        if query:
            df = store["users_df"]
            found = df[(df["ID"].str.upper() == query.upper()) | (df["代號"] == query)]
            if not found.empty:
                for _, row in found.iterrows():
                    st.success(f"**{row['代號']}（{row['ID']}）** 目前狀態：**`{row['狀態']}`**")

                    restored_user = {
                        "id": row["ID"],
                        "name": row["代號"],
                        "slot": row["時段"],
                        "have": list(row["持有清單"]),
                        "want": list(row["願望清單"]),
                        "condition": row["卡況"],
                    }

                    if row["狀態"] == "配對鎖定中":
                        code = store["user_to_match"].get(row["ID"])
                        match = store["active_matches"].get(code)
                        if match:
                            st.info(f"你的面交代碼：**`{code}`** ｜ 防冒領核對碼：**`#{match['pin']}`**")
                        if st.button(f"👉 進入 {row['ID']} 的確認出發／面交頁面", key=f"go_match_{row['ID']}", type="primary", use_container_width=True):
                            st.session_state.current_user = restored_user
                            st.session_state.is_editing = False
                            st.session_state.step = "matched"
                            st.rerun()

                    elif row["狀態"] == "等待中":
                        if st.button(f"👉 進入 {row['ID']} 的排隊／編輯頁面", key=f"go_wait_{row['ID']}", type="primary", use_container_width=True):
                            st.session_state.current_user = restored_user
                            st.session_state.is_editing = False
                            st.session_state.step = "waiting"
                            st.rerun()

                    elif row["狀態"] == "編輯中":
                        if st.button(f"👉 繼續編輯 {row['ID']} 的登記資料", key=f"go_edit_{row['ID']}", type="primary", use_container_width=True):
                            st.session_state.current_user = restored_user
                            st.session_state.is_editing = True
                            st.session_state.step = "register"
                            st.rerun()
            else:
                removed = [
                    log for log in reversed(store["removed_log"])
                    if log["ID"].upper() == query.upper() or log["代號"] == query
                ]
                if removed:
                    last = removed[0]
                    st.warning(f"**{last['代號']}（{last['ID']}）** 已不在名單內，最後紀錄原因：**`{last['原因']}`**（如需交換請重新登記）。")
                else:
                    st.caption("查無此 ID 或暱稱的紀錄。")


def render_supply_demand_chart():
    df = store["users_df"]
    waiting_df = df[df["狀態"] == "等待中"]

    supply_counts = {c: 0 for c in CARD_LIST}
    demand_counts = {c: 0 for c in CARD_LIST}

    for _, row in waiting_df.iterrows():
        for c in row["持有清單"]:
            if c in supply_counts:
                supply_counts[c] += 1
        for c in row["願望清單"]:
            if c in demand_counts:
                demand_counts[c] += 1

    chart_df = pd.DataFrame({
        "供給（場內有人持有）": [supply_counts[c] for c in CARD_LIST],
        "需求（場內有人想要）": [demand_counts[c] for c in CARD_LIST],
    }, index=CARD_LIST)

    with st.expander("📊 現場小卡供需熱度表（點開查看哪張最好換）", expanded=True):
        st.caption(f"目前場內等待配對人數：**{len(waiting_df)} 人**")
        st.bar_chart(chart_df, height=220)


# --- 主標題 ---
st.title("🌱 皮克敏快閃店 小卡交換")

if st.session_state.notice:
    st.info(st.session_state.notice)
    st.session_state.notice = None

# ==========================================
# 階段 1：登記 / 編輯頁面
# ==========================================
if st.session_state.step == "register":
    render_status_lookup()
    render_supply_demand_chart()

    editing = st.session_state.is_editing and bool(st.session_state.current_user)
    prev = st.session_state.current_user if editing else {}

    if editing:
        st.info(f"✏️ 正在編輯 **{prev['name']}（{prev['id']}）** 的登記資料，儲存後將以新條件重新配對！")
    else:
        st.caption("登記你的小卡（支援多張持有與 1～3 願望順位），系統立即以 TTC 循環演算法為你配對！")

    default_name = prev.get("name", "")
    default_slot_idx = TIME_SLOTS.index(prev["slot"]) if editing and prev.get("slot") in TIME_SLOTS else 0
    default_have = prev.get("have", []) if editing else []
    default_want = prev.get("want", []) if editing else []

    with st.container(border=True):
        with st.form("register_form"):
            name = st.text_input("你的暱稱 / 代號", value=default_name, placeholder="例如：小華")
            slot = st.selectbox("入場時段", TIME_SLOTS, index=default_slot_idx)

            col1, col2 = st.columns(2)
            with col1:
                have_cards = st.multiselect(
                    "你手上有的卡片（可複選，最多 3 張）",
                    CARD_LIST,
                    default=default_have,
                    max_selections=3,
                    placeholder="請選擇持有的卡..."
                )
            with col2:
                want_cards = st.multiselect(
                    "你想要的卡片（依選擇順序排優先，最多 3 張）",
                    CARD_LIST,
                    default=default_want,
                    max_selections=3,
                    placeholder="請依序選擇..."
                )

            condition_ok = st.checkbox(
                "我確認卡片無明顯廠損／折痕，並願意於現場面交時共同對光確認",
                value=True if editing else False
            )

            btn_label = "💾 儲存修改並重新配對" if editing else "✨ 開始配對"
            submitted = st.form_submit_button(btn_label, type="primary", use_container_width=True)

    if submitted:
        overlap = set(have_cards) & set(want_cards)
        if not name.strip() or not have_cards or not want_cards:
            st.warning("請填寫暱稱，並至少各選擇 1 張「持有」與「想要」的卡片喔！")
        elif overlap:
            st.warning(f"願望清單裡不能包含自己手上已有的卡片：{', '.join(overlap)}")
        elif not condition_ok:
            st.warning("為避免現場卡況爭議，請先勾選「確認卡片無明顯廠損」喔！")
        else:
            with store["lock"]:
                if editing:
                    user_id = prev["id"]
                else:
                    user_id = f"U{store['user_id_counter']:03d}"
                    store["user_id_counter"] += 1

                user = {
                    "id": user_id,
                    "name": name.strip(),
                    "slot": slot,
                    "have": have_cards,
                    "want": want_cards,
                    "condition": "無明顯廠損"
                }
                st.session_state.current_user = user
                st.session_state.is_editing = False

                match_obj = find_ttc_match(user)

                if match_obj:
                    st.session_state.step = "matched"
                else:
                    upsert_user_to_pool(user, status="等待中")
                    st.session_state.step = "waiting"
            st.rerun()

# ==========================================
# 階段 2：配對成功 → 兩段式倒數（1 分鐘出發 + 5 分鐘面交）
# ==========================================
elif st.session_state.step == "matched":
    u = st.session_state.current_user
    match_code = store["user_to_match"].get(u.get("id"))
    r = store["active_matches"].get(match_code) if match_code else None

    if not r:
        uid = u.get("id")
        if uid in store["users_df"]["ID"].values:
            st.session_state.notice = "對方已取消或變更本次配對，系統已將你放回排隊名單等待下一位夥伴！"
            st.session_state.step = "waiting"
        else:
            removed = [log for log in reversed(store["removed_log"]) if log["ID"] == uid]
            reason = removed[0]["原因"] if removed else "已完成交換或超時移出"
            st.session_state.notice = f"你的登記（{uid}）已結束，原因：【{reason}】。如需繼續交換，請重新登記。"
            st.session_state.current_user = {}
            st.session_state.step = "register"
        st.rerun()

    with st.container(border=True):
        if r["type"] == "2p":
            st.success("### 🎉 配對成功！（2 人直接交換）")
        else:
            st.info("### 🔗 配對成功！（3 人 TTC 連鎖循環交換）")

        m_col1, m_col2 = st.columns(2)
        with m_col1:
            st.metric(label="面交代碼（請至 A 區交換站）", value=r["code"])
        with m_col2:
            st.metric(label="防冒領核對碼（雙方對照）", value=f"#{r['pin']}")

        st.markdown(f"**配對成員：** {r['members']}")
        st.markdown(f"**交換方式：**\n{r['detail']}")
        st.caption("💡 現場面交請共同出示此畫面並對光確認卡況無誤後再交換。")

    render_countdown_and_actions(r["code"], u["id"], u)

    if st.button("✏️ 我想修改我的登記資料（取消本次配對）", use_container_width=True):
        with store["lock"]:
            all_ids = r["all_member_ids"]
            partner_ids = [mid for mid in all_ids if mid != u["id"]]
            set_users_status(partner_ids, "等待中")
            set_users_status([u["id"]], "編輯中")
            store["active_matches"].pop(r["code"], None)
            for mid in all_ids:
                store["user_to_match"].pop(mid, None)
        st.session_state.is_editing = True
        st.session_state.step = "register"
        st.rerun()

# ==========================================
# 階段 3：排隊等待中
# ==========================================
elif st.session_state.step == "waiting":
    u = st.session_state.current_user
    render_waiting_poller(u.get("id"))

    with st.container(border=True):
        st.warning("### ⏳ 排隊配對中（自動偵測中...）")
        st.markdown(f"**{u['name']}（{u['id']}）** 你好！目前 `{u['slot']}` 時段暫時沒有符合的夥伴。")
        st.markdown(
            f"* **持有卡片：** {', '.join(u['have'])}\n"
            f"* **願望順序：** {' → '.join(u['want'])}\n"
            f"* **卡況狀態：** {u['condition']}"
        )
        st.info(
            f"📸 **請記得截圖保留你的使用者代碼：`{u['id']}`**\n\n"
            "• 若不小心滑掉或重整網頁，可回首頁用「查詢我的目前狀態 / 恢復進度」輸入代碼直接回到原本畫面。\n"
            "• 配對成功後，需在 **1 分鐘內** 點擊「我已出發」，請留意手機畫面動態避免逾時被移出！"
        )

    col1, col2 = st.columns(2)
    with col1:
        if st.button("✏️ 編輯我的登記資料", type="primary", use_container_width=True):
            with store["lock"]:
                set_users_status([u["id"]], "編輯中")
            st.session_state.is_editing = True
            st.session_state.step = "register"
            st.rerun()
    with col2:
        if st.button("🗑️ 取消排隊並移出名單", use_container_width=True):
            with store["lock"]:
                remove_users_by_ids([u["id"]], reason="自行取消登記")
            st.session_state.current_user = {}
            st.session_state.is_editing = False
            st.session_state.step = "register"
            st.rerun()

# ==========================================
# 階段 4：交換完成
# ==========================================
elif st.session_state.step == "done":
    st.balloons()
    with st.container(border=True):
        st.success("### 🌟 交換完成！祝你逛展愉快！")
        st.markdown("你的資料與交換夥伴皆已從場內待配對名單中移除。")
    if st.button("再登記其他小卡", type="primary", use_container_width=True):
        st.session_state.current_user = {}
        st.session_state.is_editing = False
        st.session_state.step = "register"
        st.rerun()

# --- 工作人員後台 ---
st.write("")
with st.expander("🔧 工作人員後台（查看全場即時名單與移出紀錄）"):
    st.subheader("目前場內名單")
    st.dataframe(store["users_df"], use_container_width=True, hide_index=True)

    if store["removed_log"]:
        st.subheader("已移出名單紀錄（已完成／放鳥／逾時／自行取消）")
        st.dataframe(pd.DataFrame(store["removed_log"]), use_container_width=True, hide_index=True)

    st.divider()
    if st.button("🔄 重置場內資料", use_container_width=True):
        with store["lock"]:
            store["users_df"] = create_initial_df()
            store["user_id_counter"] = 6
            store["code_counter"] = 1
            store["active_matches"].clear()
            store["user_to_match"].clear()
            store["removed_log"].clear()
        st.session_state.current_user = {}
        st.session_state.is_editing = False
        st.session_state.step = "register"
        st.rerun()
