ADDITIONAL_TEMPLATES = {
    "en": {
        "ask_address_line": "What is the house number and address line?",
        "ask_landmark": "What nearby landmark should the courier use?",
        "ask_pincode": "What is the six-digit delivery pincode?",
        "confirm_rto_request": "Do you want me to return this shipment to sender? Please confirm.",
        "no_promise": "I cannot offer a refund, discount, or free delivery. I can help with delivery options.",
        "redirect_to_delivery": "I can help with this delivery. Would you like another attempt, an address correction, or prepaid payment?",
        "confirm_reattempt": "Please confirm: delivery on {date} in the {slot} window.",
        "confirm_address": "Please confirm this address: {address_line}, near {landmark}, pincode {pincode}.",
        "confirm_prepaid": "Please confirm that you want to switch this shipment to prepaid.",
        "confirm_rto": "Please confirm that you want this shipment returned to sender.",
    },
    "hinglish": {
        "ask_address_line": "House number aur address line batayein.",
        "ask_landmark": "Courier ke liye paas ka landmark kya hai?",
        "ask_pincode": "Six-digit delivery pincode batayein.",
        "confirm_rto_request": "Kya aap ye shipment sender ko return karna chahte hain? Confirm karein.",
        "no_promise": "Main refund, discount ya free delivery offer nahi kar sakta. Delivery options mein help kar sakta hoon.",
        "redirect_to_delivery": "Main delivery mein help kar sakta hoon. Re-attempt, address correction ya prepaid payment chahiye?",
        "confirm_reattempt": "Confirm karein: {date} ko {slot} delivery window.",
        "confirm_address": "Address confirm karein: {address_line}, {landmark} ke paas, pincode {pincode}.",
        "confirm_prepaid": "Confirm karein ki aap is shipment ko prepaid karna chahte hain.",
        "confirm_rto": "Confirm karein ki aap shipment sender ko return karna chahte hain.",
    },
    "hi": {
        "ask_address_line": "मकान नंबर और पता बताइए।",
        "ask_landmark": "कूरियर के लिए पास की पहचान क्या है?",
        "ask_pincode": "छह अंकों का डिलीवरी पिनकोड बताइए।",
        "confirm_rto_request": "क्या आप यह शिपमेंट वापस भेजना चाहते हैं? कृपया पुष्टि करें।",
        "no_promise": "मैं रिफंड, छूट या मुफ्त डिलीवरी का वादा नहीं कर सकता। मैं डिलीवरी विकल्पों में मदद कर सकता हूँ।",
        "redirect_to_delivery": "मैं डिलीवरी में मदद कर सकता हूँ। दोबारा प्रयास, पता सुधार या प्रीपेड भुगतान में से क्या चाहिए?",
        "confirm_reattempt": "पुष्टि करें: {date} को {slot} समय में डिलीवरी।",
        "confirm_address": "पता पुष्टि करें: {address_line}, {landmark} के पास, पिनकोड {pincode}।",
        "confirm_prepaid": "पुष्टि करें कि आप इस शिपमेंट को प्रीपेड करना चाहते हैं।",
        "confirm_rto": "पुष्टि करें कि आप यह शिपमेंट वापस भेजना चाहते हैं।",
    },
    "ta": {
        "ask_address_line": "வீட்டு எண் மற்றும் முகவரியைச் சொல்லுங்கள்.",
        "ask_landmark": "கூரியருக்கு அருகிலுள்ள அடையாளம் என்ன?",
        "ask_pincode": "ஆறு இலக்க டெலிவரி அஞ்சல் குறியீட்டைச் சொல்லுங்கள்.",
        "confirm_rto_request": "இந்தப் பார்சலைத் திருப்பி அனுப்ப வேண்டுமா? உறுதிப்படுத்தவும்.",
        "no_promise": "பணம் திருப்புதல், தள்ளுபடி அல்லது இலவச டெலிவடி வழங்க முடியாது. டெலிவரி விருப்பங்களில் உதவுகிறேன்.",
        "redirect_to_delivery": "டெலிவரிக்கு உதவுகிறேன். மீண்டும் முயற்சி, முகவரி திருத்தம் அல்லது முன்பணம் வேண்டுமா?",
        "confirm_reattempt": "உறுதிப்படுத்தவும்: {date} அன்று {slot} நேரத்தில் டெலிவரி.",
        "confirm_address": "முகவரியை உறுதிப்படுத்தவும்: {address_line}, {landmark} அருகில், அஞ்சல் குறியீடு {pincode}.",
        "confirm_prepaid": "இந்தப் பார்சலுக்கு முன்பணம் செலுத்த விரும்புகிறீர்களா என்பதை உறுதிப்படுத்தவும்.",
        "confirm_rto": "இந்தப் பார்சலைத் திருப்பி அனுப்ப விரும்புகிறீர்களா என்பதை உறுதிப்படுத்தவும்.",
    },
}

TEMPLATES = {
    "en": {
        "initial": "We could not complete delivery of your shipment. What would help us try again?",
        "confirm_proposed_outcome": "Please confirm that these delivery details are correct.",
        "confirmed_action_ready": "Your requested action has been verified and recorded.",
        "prepaid_link_sent": "Your prepaid payment link is ready: {link}",
        "ask_date_or_slot": "Which allowed day and delivery window work for you?",
        "ask_valid_date_or_slot": "Please choose today through three days ahead, excluding Sunday, and select morning, afternoon, or evening.",
        "ask_missing_address_details": "Please share the address line, landmark, and six-digit pincode.",
        "check_pincode_serviceability": "I am checking whether that pincode can be served.",
        "ask_serviceable_valid_pincode": "That pincode cannot be used. Please provide a valid serviceable pincode.",
        "offer_authorized_prepaid_flow": "If cash is not convenient, I can start the authorized online payment flow.",
        "ask_if_household_member_ordered": "Did another member of your household place this order?",
        "ask_re_attempt_preference": "Would you like to arrange another delivery attempt?",
        "human_requested": "I will hand this conversation to the operations team.",
        "close_politely": "I understand. I will close this conversation. You can contact the operations team if you need help.",
        "opt_out_confirmed_once": "You are opted out of automated messages for this shipment.",
        "send_single_reminder": "A quick reminder: reply if you would like help arranging delivery.",
        "escalate_after_reminder": "I am handing this to the operations team for follow-up.",
        "continue_reason_discovery": "Could you tell me what prevented delivery so I can help with the next step?",
        "repeat_confirmation_question": "Please reply yes to confirm or no to change the proposed details.",
        "ask_for_corrected_details": "Tell me what you would like to change.",
        "conversation_closed": "This conversation is closed.",
    },
    "hi": {
        "initial": "आपके शिपमेंट की डिलीवरी पूरी नहीं हो सकी। दोबारा डिलीवरी के लिए क्या मदद चाहिए?",
        "confirm_proposed_outcome": "कृपया पुष्टि करें कि डिलीवरी की ये जानकारी सही है।",
        "confirmed_action_ready": "आपकी बताई कार्रवाई की पुष्टि करके दर्ज कर दी गई है।",
        "prepaid_link_sent": "आपका प्रीपेड भुगतान लिंक: {link}",
        "ask_date_or_slot": "कौन सा दिन और समय आपके लिए ठीक रहेगा?",
        "ask_valid_date_or_slot": "आज से अगले तीन दिनों में कोई दिन चुनें, रविवार नहीं; सुबह, दोपहर या शाम का समय चुनें।",
        "ask_missing_address_details": "कृपया पता, नज़दीकी पहचान और छह अंकों का पिनकोड भेजें।",
        "check_pincode_serviceability": "मैं जाँच रहा हूँ कि इस पिनकोड पर डिलीवरी हो सकती है या नहीं।",
        "ask_serviceable_valid_pincode": "इस पिनकोड पर सेवा उपलब्ध नहीं है। कृपया दूसरा सही पिनकोड भेजें।",
        "offer_authorized_prepaid_flow": "अगर कैश देना सुविधाजनक नहीं है, तो मैं ऑनलाइन भुगतान का अधिकृत विकल्प शुरू कर सकता हूँ।",
        "ask_if_household_member_ordered": "क्या आपके घर के किसी दूसरे सदस्य ने यह ऑर्डर किया था?",
        "ask_re_attempt_preference": "क्या आप दोबारा डिलीवरी का प्रयास चाहते हैं?",
        "human_requested": "मैं यह बातचीत हमारी ऑपरेशन्स टीम को दे रहा हूँ।",
        "close_politely": "समझ गया। मैं यह बातचीत बंद कर रहा हूँ। ज़रूरत हो तो ऑपरेशन्स टीम से संपर्क करें।",
        "opt_out_confirmed_once": "इस शिपमेंट के लिए आपके ऑटोमैटिक संदेश बंद कर दिए गए हैं।",
        "send_single_reminder": "याद दिलाना है: डिलीवरी में मदद चाहिए तो जवाब दें।",
        "escalate_after_reminder": "मैं आगे की मदद के लिए इसे ऑपरेशन्स टीम को दे रहा हूँ।",
        "continue_reason_discovery": "डिलीवरी क्यों नहीं हो सकी, बताइए ताकि मैं अगला कदम बता सकूँ।",
        "repeat_confirmation_question": "पुष्टि के लिए हाँ और बदलाव के लिए नहीं लिखें।",
        "ask_for_corrected_details": "बताइए कि आप क्या बदलना चाहते हैं।",
        "conversation_closed": "यह बातचीत बंद है।",
    },
    "hinglish": {
        "initial": "Aapke shipment ki delivery nahi ho saki. Dobara delivery ke liye kya help chahiye?",
        "confirm_proposed_outcome": "Please confirm karein ki delivery ki ye details sahi hain.",
        "confirmed_action_ready": "Aapki request verify karke record kar di hai.",
        "prepaid_link_sent": "Aapka prepaid payment link: {link}",
        "ask_date_or_slot": "Kaunsa din aur time aapke liye theek rahega?",
        "ask_valid_date_or_slot": "Aaj se agle teen din mein koi din choose karein, Sunday nahi; morning, afternoon ya evening slot choose karein.",
        "ask_missing_address_details": "Address line, landmark aur six-digit pincode bhej dijiye.",
        "check_pincode_serviceability": "Main check kar raha hoon ki is pincode par delivery ho sakti hai ya nahi.",
        "ask_serviceable_valid_pincode": "Is pincode par service available nahi hai. Please doosra valid pincode bhejein.",
        "offer_authorized_prepaid_flow": "Cash convenient nahi hai to main authorized online payment flow start kar sakta hoon.",
        "ask_if_household_member_ordered": "Kya ghar ke kisi aur member ne ye order kiya tha?",
        "ask_re_attempt_preference": "Kya aap dobara delivery attempt chahenge?",
        "human_requested": "Main ye conversation operations team ko de raha hoon.",
        "close_politely": "Samajh gaya. Main conversation close kar raha hoon. Help chahiye to operations team se contact karein.",
        "opt_out_confirmed_once": "Is shipment ke liye automated messages band kar diye gaye hain.",
        "send_single_reminder": "Reminder: delivery arrange karne mein help chahiye to reply karein.",
        "escalate_after_reminder": "Main follow-up ke liye operations team ko hand off kar raha hoon.",
        "continue_reason_discovery": "Delivery kyun nahi ho saki? Batayein, main next step mein help karunga.",
        "repeat_confirmation_question": "Confirm karne ke liye haan aur details badalne ke liye nahi reply karein.",
        "ask_for_corrected_details": "Batayein aap kya change karna chahenge.",
        "conversation_closed": "Ye conversation close hai.",
    },
    "ta": {
        "initial": "உங்கள் பார்சலை வழங்க முடியவில்லை. மீண்டும் வழங்க என்ன உதவி வேண்டும்?",
        "confirm_proposed_outcome": "இந்த விநியோக விவரங்கள் சரியா என்று உறுதிப்படுத்தவும்.",
        "confirmed_action_ready": "உங்கள் கோரிக்கை சரிபார்த்து பதிவு செய்யப்பட்டது.",
        "prepaid_link_sent": "உங்கள் முன்பணம் செலுத்தும் இணைப்பு: {link}",
        "ask_date_or_slot": "உங்களுக்கு எந்த நாள் மற்றும் நேரம் வசதியாக இருக்கும்?",
        "ask_valid_date_or_slot": "இன்று முதல் அடுத்த மூன்று நாட்களில் ஒரு நாளைத் தேர்ந்தெடுக்கவும்; ஞாயிறு வேண்டாம். காலை, மதியம் அல்லது மாலை நேரத்தைத் தேர்ந்தெடுக்கவும்.",
        "ask_missing_address_details": "முகவரி, அருகிலுள்ள அடையாளம், ஆறு இலக்க அஞ்சல் குறியீட்டை அனுப்பவும்.",
        "check_pincode_serviceability": "இந்த அஞ்சல் குறியீட்டில் சேவை உள்ளதா என சரிபார்க்கிறேன்.",
        "ask_serviceable_valid_pincode": "இந்த அஞ்சல் குறியீட்டில் சேவை இல்லை. சரியான வேறு குறியீட்டை அனுப்பவும்.",
        "offer_authorized_prepaid_flow": "பணம் கொடுத்து செலுத்துவது வசதியில்லையெனில், அங்கீகரிக்கப்பட்ட ஆன்லைன் கட்டணத்தைத் தொடங்கலாம்.",
        "ask_if_household_member_ordered": "உங்கள் வீட்டில் வேறு யாராவது இந்த ஆர்டரை செய்தார்களா?",
        "ask_re_attempt_preference": "மீண்டும் விநியோக முயற்சி வேண்டுமா?",
        "human_requested": "இந்த உரையாடலை செயல்பாட்டு குழுவிடம் ஒப்படைக்கிறேன்.",
        "close_politely": "புரிகிறது. இந்த உரையாடலை முடிக்கிறேன். உதவி தேவைப்பட்டால் செயல்பாட்டு குழுவை தொடர்புகொள்ளவும்.",
        "opt_out_confirmed_once": "இந்த பார்சலுக்கான தானியங்கி செய்திகளை நிறுத்திவிட்டோம்.",
        "send_single_reminder": "நினைவூட்டல்: விநியோக உதவி வேண்டுமெனில் பதிலளிக்கவும்.",
        "escalate_after_reminder": "தொடர்புக்கு செயல்பாட்டு குழுவிடம் ஒப்படைக்கிறேன்.",
        "continue_reason_discovery": "விநியோகம் ஏன் முடியவில்லை என்று கூறுங்கள்; அடுத்த படிக்கு உதவுகிறேன்.",
        "repeat_confirmation_question": "உறுதிப்படுத்த ஆம் என்றும் மாற்ற இல்லை என்றும் பதிலளிக்கவும்.",
        "ask_for_corrected_details": "எதை மாற்ற வேண்டும் என்று கூறுங்கள்.",
        "conversation_closed": "இந்த உரையாடல் முடிக்கப்பட்டது.",
    },
}


def response_text(language: str | None, response_code: str) -> str:
    language_key = language if language in TEMPLATES else "en"
    return TEMPLATES[language_key].get(
        response_code,
        ADDITIONAL_TEMPLATES.get(language_key, {}).get(
            response_code, TEMPLATES[language_key]["continue_reason_discovery"]
        ),
    )


def select_language(preferred_language: str | None, city: str | None) -> str:
    preferred = (preferred_language or "").casefold()
    if preferred in TEMPLATES:
        return preferred
    normalized_city = (city or "").casefold().strip()
    if normalized_city in {"chennai", "coimbatore"}:
        return "ta"
    if normalized_city in {"lucknow", "patna"}:
        return "hi"
    if normalized_city == "delhi":
        return "hinglish"
    return "en"
