import logging
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup, ChatMember
)
from telegram.ext import (
    ApplicationBuilder, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ContextTypes, ConversationHandler
)

from config import (
    BOT_TOKEN, ADMIN_ID, REQUIRED_CHANNELS,
    REFER_REWARD, MIN_WITHDRAW, MAX_WITHDRAW
)
import database as db
from keep_alive import keep_alive

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ConversationHandler states
ASK_AMOUNT, ASK_UPI = range(2)


# ══════════════════════════════════════════════════════════════
# HELPER FUNCTIONS
# ══════════════════════════════════════════════════════════════

async def check_joined_all(bot, user_id: int) -> bool:
    """Check karo user ne sabhi channels join kiye hain ya nahi."""
    for ch in REQUIRED_CHANNELS:
        try:
            member = await bot.get_chat_member(ch["username"], user_id)
            if member.status in [ChatMember.LEFT, ChatMember.BANNED]:
                return False
        except Exception:
            return False
    return True


def join_channels_keyboard():
    """4 channel join karne ke buttons + ek verify button."""
    buttons = [
        [InlineKeyboardButton(f"📢 {ch['name']}", url=ch["link"])]
        for ch in REQUIRED_CHANNELS
    ]
    buttons.append([InlineKeyboardButton("✅ Maine Join Kar Liya", callback_data="verify_join")])
    return InlineKeyboardMarkup(buttons)


def main_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔗 Refer",              callback_data="refer"),
         InlineKeyboardButton("📋 Refer List Check",   callback_data="refer_list")],
        [InlineKeyboardButton("💸 Withdraw",           callback_data="withdraw"),
         InlineKeyboardButton("💰 Check Balance",      callback_data="check_balance")],
    ])


# ══════════════════════════════════════════════════════════════
# /start COMMAND
# ══════════════════════════════════════════════════════════════

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    args = context.args
    referrer_id = int(args[0]) if args and args[0].isdigit() else None

    # DB me user store karo (agar pehli baar hai)
    existing = db.get_user(user.id)
    if not existing:
        db.create_user(
            user_id=user.id,
            username=user.username,
            full_name=user.full_name,
            referred_by=referrer_id if referrer_id != user.id else None,
        )

    # Channel join check
    joined = await check_joined_all(context.bot, user.id)
    if not joined:
        await update.message.reply_text(
            "👋 *Welcome!*\n\n"
            "Bot use karne ke liye pehle yeh *4 Channels Join* karo 👇",
            parse_mode="Markdown",
            reply_markup=join_channels_keyboard(),
        )
        return

    # Referral credit (new user jo already referred nahi hua)
    if referrer_id and referrer_id != user.id and not db.already_referred(user.id):
        referrer = db.get_user(referrer_id)
        if referrer:
            db.add_referral(referrer_id, user.id, REFER_REWARD)
            db.update_balance(referrer_id, REFER_REWARD)
            # Referrer ko notify karo
            try:
                await context.bot.send_message(
                    referrer_id,
                    f"🎉 *Badhai ho!*\n"
                    f"Aapke refer se *{user.full_name}* join hua!\n"
                    f"Aapke balance mein *₹{REFER_REWARD:.2f}* add ho gaya! 💰",
                    parse_mode="Markdown",
                )
            except Exception:
                pass

    await update.message.reply_text(
        f"✅ *Welcome, {user.first_name}!*\n\n"
        f"💰 Aap refer karke paisa kamao!\n"
        f"• Har refer = *₹{REFER_REWARD:.2f}*\n"
        f"• Jitne chahe utne refer karo!\n\n"
        f"Neeche se option chunein 👇",
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(),
    )


# ══════════════════════════════════════════════════════════════
# VERIFY JOIN CALLBACK
# ══════════════════════════════════════════════════════════════

async def verify_join(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user

    joined = await check_joined_all(context.bot, user.id)
    if not joined:
        unjoin_list = []
        for ch in REQUIRED_CHANNELS:
            try:
                m = await context.bot.get_chat_member(ch["username"], user.id)
                if m.status in [ChatMember.LEFT, ChatMember.BANNED]:
                    unjoin_list.append(ch["name"])
            except Exception:
                unjoin_list.append(ch["name"])

        await query.edit_message_text(
            f"❌ Aapne abhi tak yeh channels join nahi kiye:\n"
            + "\n".join(f"• {n}" for n in unjoin_list)
            + "\n\nSabhi join karne ke baad *✅ Maine Join Kar Liya* press karo.",
            parse_mode="Markdown",
            reply_markup=join_channels_keyboard(),
        )
        return

    await query.edit_message_text(
        f"✅ *Shukriya! Sabhi Channels Join Ho Gaye!*\n\n"
        f"Ab aap bot use kar sakte ho 🎉",
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(),
    )


# ══════════════════════════════════════════════════════════════
# CHANNEL CHECK MIDDLEWARE (callbacks ke liye)
# ══════════════════════════════════════════════════════════════

async def _require_join(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Returns True agar user joined hai, warna join message bhejta hai."""
    user = update.effective_user or update.callback_query.from_user
    joined = await check_joined_all(context.bot, user.id)
    if not joined:
        kb = join_channels_keyboard()
        if update.callback_query:
            await update.callback_query.answer("Pehle sabhi channels join karo!", show_alert=True)
            await update.callback_query.edit_message_text(
                "❌ Aapne channel(s) unjoin kar diye!\nDobara join karo:",
                reply_markup=kb,
            )
        else:
            await update.message.reply_text(
                "❌ Pehle sabhi channels join karo!", reply_markup=kb
            )
        return False
    return True


# ══════════════════════════════════════════════════════════════
# REFER
# ══════════════════════════════════════════════════════════════

async def refer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if not await _require_join(update, context):
        return

    user = query.from_user
    bot_info = await context.bot.get_me()
    link = f"https://t.me/{bot_info.username}?start={user.id}"
    count = db.get_referral_count(user.id)
    earned = count * REFER_REWARD

    await query.edit_message_text(
        f"🔗 *Aapka Refer Link:*\n`{link}`\n\n"
        f"👥 Total Refers: *{count}*\n"
        f"💰 Refer Se Kamaai: *₹{earned:.2f}*\n\n"
        f"Yeh link share karo aur dosto ke join karne par *₹{REFER_REWARD:.2f}* kamao!",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Back", callback_data="main_menu")]
        ]),
    )


# ══════════════════════════════════════════════════════════════
# REFER LIST
# ══════════════════════════════════════════════════════════════

async def refer_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if not await _require_join(update, context):
        return

    user = query.from_user
    refs = db.get_referral_list(user.id)

    if not refs:
        text = "📋 *Aapki Refer List Khaali Hai*\n\nAbhi tak kisi ko refer nahi kiya."
    else:
        lines = [f"📋 *Aapki Refer List ({len(refs)} log):*\n"]
        for i, r in enumerate(refs, 1):
            date = str(r["created_at"])[:10]
            lines.append(f"{i}. User `{r['referred_id']}` — ₹{r['amount']:.2f} — {date}")
        text = "\n".join(lines)

    await query.edit_message_text(
        text,
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Back", callback_data="main_menu")]
        ]),
    )


# ══════════════════════════════════════════════════════════════
# CHECK BALANCE
# ══════════════════════════════════════════════════════════════

async def check_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if not await _require_join(update, context):
        return

    user = query.from_user
    bal = db.get_balance(user.id)
    count = db.get_referral_count(user.id)

    await query.edit_message_text(
        f"💰 *Aapka Balance:* ₹{bal:.2f}\n\n"
        f"👥 Total Refers: {count}\n"
        f"📤 Minimum Withdraw: ₹{MIN_WITHDRAW:.0f}\n"
        f"📥 Maximum Withdraw: ₹{MAX_WITHDRAW:.0f}",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("💸 Withdraw Karo", callback_data="withdraw")],
            [InlineKeyboardButton("🔙 Back", callback_data="main_menu")],
        ]),
    )


# ══════════════════════════════════════════════════════════════
# WITHDRAW - ConversationHandler
# ══════════════════════════════════════════════════════════════

async def withdraw_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if not await _require_join(update, context):
        return ConversationHandler.END

    user = query.from_user
    bal = db.get_balance(user.id)

    if bal < MIN_WITHDRAW:
        await query.edit_message_text(
            f"❌ *Insufficient Balance!*\n\n"
            f"Aapka balance: ₹{bal:.2f}\n"
            f"Minimum withdraw: ₹{MIN_WITHDRAW:.0f}\n\n"
            f"Aur refer karo aur balance badhao! 💪",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Back", callback_data="main_menu")]
            ]),
        )
        return ConversationHandler.END

    await query.edit_message_text(
        f"💸 *Withdraw Request*\n\n"
        f"Aapka Balance: ₹{bal:.2f}\n"
        f"Limit: ₹{MIN_WITHDRAW:.0f} – ₹{MAX_WITHDRAW:.0f}\n\n"
        f"Kitna withdraw karna chahte ho? Amount bhejo:",
        parse_mode="Markdown",
    )
    return ASK_AMOUNT


async def got_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    try:
        amount = float(text)
    except ValueError:
        await update.message.reply_text("❌ Galat amount! Sirf number likho (jaise: 50)")
        return ASK_AMOUNT

    user_id = update.effective_user.id
    bal = db.get_balance(user_id)

    if amount < MIN_WITHDRAW or amount > MAX_WITHDRAW:
        await update.message.reply_text(
            f"❌ Amount ₹{MIN_WITHDRAW:.0f} aur ₹{MAX_WITHDRAW:.0f} ke beech honi chahiye."
        )
        return ASK_AMOUNT

    if amount > bal:
        await update.message.reply_text(
            f"❌ Itna balance nahi hai!\nAapka balance: ₹{bal:.2f}"
        )
        return ASK_AMOUNT

    context.user_data["withdraw_amount"] = amount
    await update.message.reply_text(
        f"✅ Amount: ₹{amount:.2f}\n\nAb apna *UPI ID* bhejo (jaise: name@upi):",
        parse_mode="Markdown",
    )
    return ASK_UPI


async def got_upi(update: Update, context: ContextTypes.DEFAULT_TYPE):
    upi_id = update.message.text.strip()
    amount = context.user_data.get("withdraw_amount", 0)
    user = update.effective_user

    if not upi_id or len(upi_id) < 5:
        await update.message.reply_text("❌ Galat UPI ID! Sahi UPI ID bhejo.")
        return ASK_UPI

    # Balance deduct karo
    success = db.deduct_balance(user.id, amount)
    if not success:
        await update.message.reply_text("❌ Balance deduct nahi hua. Dobara try karo.")
        return ConversationHandler.END

    # Request create karo
    db.create_withdraw_request(user.id, amount, upi_id)

    # Confirm user ko
    await update.message.reply_text(
        f"✅ *Withdraw Request Submit Ho Gaya!*\n\n"
        f"💰 Amount: ₹{amount:.2f}\n"
        f"🏦 UPI ID: `{upi_id}`\n\n"
        f"Admin approve karne ke baad aapko notify kiya jayega.",
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(),
    )

    # Admin ko notify karo
    pending = db.get_pending_withdrawals()
    req = pending[-1] if pending else None
    if req:
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✅ Approve", callback_data=f"wd_approve_{req['id']}"),
                InlineKeyboardButton("❌ Cancel & Refund", callback_data=f"wd_cancel_{req['id']}"),
            ]
        ])
        try:
            await context.bot.send_message(
                ADMIN_ID,
                f"📤 *Naya Withdraw Request*\n\n"
                f"👤 User ID: `{user.id}`\n"
                f"👤 Name: {user.full_name}\n"
                f"💰 Amount: ₹{amount:.2f}\n"
                f"🏦 UPI ID: `{upi_id}`\n"
                f"🆔 Request ID: #{req['id']}",
                parse_mode="Markdown",
                reply_markup=kb,
            )
        except Exception as e:
            logger.error(f"Admin notify error: {e}")

    context.user_data.clear()
    return ConversationHandler.END


async def cancel_withdraw(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "❌ Withdraw cancel kiya gaya.", reply_markup=main_menu_keyboard()
    )
    context.user_data.clear()
    return ConversationHandler.END


# ══════════════════════════════════════════════════════════════
# ADMIN - APPROVE / CANCEL WITHDRAW
# ══════════════════════════════════════════════════════════════

async def admin_withdraw_action(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.from_user.id != ADMIN_ID:
        await query.answer("❌ Sirf admin use kar sakta hai!", show_alert=True)
        return

    data = query.data  # wd_approve_5 or wd_cancel_5
    parts = data.split("_")
    action = parts[1]       # approve / cancel
    req_id = int(parts[2])

    req = db.get_withdraw_request(req_id)
    if not req:
        await query.edit_message_text("❌ Request nahi mili!")
        return

    if req["status"] != "pending":
        await query.edit_message_text(f"⚠️ Yeh request already `{req['status']}` hai.")
        return

    if action == "approve":
        db.update_withdraw_status(req_id, "approved")
        await query.edit_message_text(
            f"✅ *Request #{req_id} APPROVED!*\n\n"
            f"💰 Amount: ₹{req['amount']:.2f}\n"
            f"🏦 UPI: `{req['upi_id']}`\n"
            f"👤 User: {req['user_id']}",
            parse_mode="Markdown",
        )
        try:
            await context.bot.send_message(
                req["user_id"],
                f"🎉 *Withdraw Successful!*\n\n"
                f"₹{req['amount']:.2f} aapke UPI `{req['upi_id']}` par bhej diya gaya hai!\n"
                f"Request ID: #{req_id}",
                parse_mode="Markdown",
                reply_markup=main_menu_keyboard(),
            )
        except Exception:
            pass

    elif action == "cancel":
        db.update_withdraw_status(req_id, "cancelled")
        # Refund karo
        db.update_balance(req["user_id"], req["amount"])
        await query.edit_message_text(
            f"❌ *Request #{req_id} CANCELLED & REFUNDED!*\n\n"
            f"💰 ₹{req['amount']:.2f} user ko refund ho gaya.",
            parse_mode="Markdown",
        )
        try:
            await context.bot.send_message(
                req["user_id"],
                f"❌ *Withdraw Cancel Ho Gaya!*\n\n"
                f"Amount: ₹{req['amount']:.2f}\n"
                f"₹{req['amount']:.2f} aapke balance mein wapas add kar diya gaya hai. 🔄\n"
                f"Request ID: #{req_id}",
                parse_mode="Markdown",
                reply_markup=main_menu_keyboard(),
            )
        except Exception:
            pass


# ══════════════════════════════════════════════════════════════
# ADMIN COMMANDS
# ══════════════════════════════════════════════════════════════

async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    pending = db.get_pending_withdrawals()
    all_users = db.get_all_users()

    text = (
        f"🛠 *Admin Panel*\n\n"
        f"👥 Total Users: {len(all_users)}\n"
        f"📤 Pending Withdrawals: {len(pending)}\n\n"
    )

    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("📤 Pending Withdrawals", callback_data="admin_pending")],
        [InlineKeyboardButton("👥 All Users", callback_data="admin_users")],
    ])

    await update.message.reply_text(text, parse_mode="Markdown", reply_markup=kb)


async def admin_pending_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.from_user.id != ADMIN_ID:
        return

    pending = db.get_pending_withdrawals()
    if not pending:
        await query.edit_message_text("✅ Koi pending withdrawal nahi hai!")
        return

    for req in pending[:10]:  # Max 10 dikhao
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✅ Approve", callback_data=f"wd_approve_{req['id']}"),
                InlineKeyboardButton("❌ Cancel & Refund", callback_data=f"wd_cancel_{req['id']}"),
            ]
        ])
        await context.bot.send_message(
            ADMIN_ID,
            f"📤 *Withdraw Request #{req['id']}*\n\n"
            f"👤 User: `{req['user_id']}`\n"
            f"💰 Amount: ₹{req['amount']:.2f}\n"
            f"🏦 UPI: `{req['upi_id']}`\n"
            f"🕐 Time: {str(req['requested_at'])[:16]}",
            parse_mode="Markdown",
            reply_markup=kb,
        )

    await query.edit_message_text(f"📤 {len(pending)} pending requests bheje gaye upar!")


async def admin_users_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.from_user.id != ADMIN_ID:
        return

    users = db.get_all_users()
    if not users:
        await query.edit_message_text("Koi user nahi mila.")
        return

    lines = [f"👥 *Total Users: {len(users)}*\n"]
    for u in users[:30]:
        refs = db.get_referral_count(u["user_id"])
        lines.append(
            f"• `{u['user_id']}` | {u.get('full_name','?')[:15]} | ₹{u['balance']:.2f} | {refs} refers"
        )
    if len(users) > 30:
        lines.append(f"\n... aur {len(users)-30} users hain.")

    await query.edit_message_text("\n".join(lines), parse_mode="Markdown")


# ══════════════════════════════════════════════════════════════
# MAIN MENU CALLBACK
# ══════════════════════════════════════════════════════════════

async def main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = query.from_user

    await query.edit_message_text(
        f"👋 *{user.first_name}, Main Menu:*\n\n"
        f"Neeche se option chunein 👇",
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(),
    )


# ══════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════

def main():
    keep_alive()  # Flask server start karo

    app = ApplicationBuilder().token(BOT_TOKEN).build()

    # Withdraw conversation
    withdraw_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(withdraw_start, pattern="^withdraw$")],
        states={
            ASK_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, got_amount)],
            ASK_UPI:    [MessageHandler(filters.TEXT & ~filters.COMMAND, got_upi)],
        },
        fallbacks=[CommandHandler("cancel", cancel_withdraw)],
        per_message=False,
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(withdraw_conv)

    app.add_handler(CallbackQueryHandler(verify_join,         pattern="^verify_join$"))
    app.add_handler(CallbackQueryHandler(refer,               pattern="^refer$"))
    app.add_handler(CallbackQueryHandler(refer_list,          pattern="^refer_list$"))
    app.add_handler(CallbackQueryHandler(check_balance,       pattern="^check_balance$"))
    app.add_handler(CallbackQueryHandler(main_menu,           pattern="^main_menu$"))
    app.add_handler(CallbackQueryHandler(admin_withdraw_action, pattern="^wd_(approve|cancel)_\\d+$"))
    app.add_handler(CallbackQueryHandler(admin_pending_list,  pattern="^admin_pending$"))
    app.add_handler(CallbackQueryHandler(admin_users_list,    pattern="^admin_users$"))

    logger.info("🤖 Bot chalu ho gaya!")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
