import type { Language } from '@/types/care'

export const PATIENT_COPY: Record<
  Language,
  {
    brandTitle: string
    brandSubtitle: string
    appTab: string
    callTab: string
    welcomeEyebrow: string
    welcomeTitle: string
    welcomeBody: string
    patientCodeLabel: string
    caregiverToggle: string
    caregiverNameLabel: string
    signInBtn: string
    privacyNote: string
    helpPrompt: string
    companionEyebrow: string
    careJourney: string
    dayLabel: string
    doctorAlertsTitle: string
    yourPlan: string
    todaysMedicines: string
    recentReadings: string
    recentCalls: string
    readyPrompt: string
    holdToTalk: string
    voiceSubtitle: string
    voiceCheckin: string
    howCanIHelp: string
    tryQuestion: string
    endAndSave: string
    signOut: string
    quickWhy: string
    quickDanger: string
    quickFine: string
    callTitle: string
    enterCaseCall: string
    callSub: string
    callButton: string
    tapToSpeak: string
    listeningCaption: string
    endCall: string
    emergencyFoot: string
  }
> = {
  en: {
    brandTitle: 'Consult-it Companion',
    brandSubtitle: 'CONNECTED RECOVERY HELPLINE',
    appTab: 'Patient app',
    callTab: 'Voice call',
    welcomeEyebrow: 'WELCOME BACK',
    welcomeTitle: 'Your recovery, supported.',
    welcomeBody: 'Sign in with your Patient ID from your discharge summary to view your care plan and talk to the helpline.',
    patientCodeLabel: 'Patient ID',
    caregiverToggle: "I'm a caregiver helping someone",
    caregiverNameLabel: 'Your name',
    signInBtn: 'Open my plan',
    privacyNote: 'Connected directly to the hospital care-plan service and clinical rule engine.',
    helpPrompt: 'Need your Patient ID? Check your discharge summary or select a demo patient.',
    companionEyebrow: 'YOUR CARE COMPANION',
    careJourney: 'ACTIVE CARE PLAN',
    dayLabel: 'Day',
    doctorAlertsTitle: 'ACTIVE CARE ALERTS',
    yourPlan: 'PRESCRIPTIONS',
    todaysMedicines: 'Prescribed medicines',
    recentReadings: 'Recent symptom & reading logs',
    recentCalls: 'Recent helpline calls',
    readyPrompt: 'Tap the mic to speak or type below',
    holdToTalk: 'Tap to start voice check-in',
    voiceSubtitle: 'Backed by LangChain + clinical safety rules',
    voiceCheckin: 'VOICE CHECK-IN',
    howCanIHelp: 'How are you feeling today?',
    tryQuestion: 'Tap a quick prompt below or speak using the microphone.',
    endAndSave: 'End check-in & save summary',
    signOut: 'Switch patient',
    quickWhy: 'Why am I taking my medicines?',
    quickDanger: 'I am having severe pain and high fever',
    quickFine: 'I am feeling fine today and took my medicine',
    callTitle: 'VOICE CALL HELPLINE',
    enterCaseCall: 'Connect to helpline',
    callSub: 'Enter a Patient ID, phone number, or leave blank to identify yourself by voice.',
    callButton: 'Start helpline call',
    tapToSpeak: 'Tap to speak',
    listeningCaption: 'I am listening. Please speak clearly.',
    endCall: 'End call',
    emergencyFoot: 'For emergencies, call 108 immediately.',
  },
  hi: {
    brandTitle: 'कंसल्ट-इट साथी',
    brandSubtitle: 'अस्पताल रिकवरी हेल्पलाइन',
    appTab: 'मरीज ऐप',
    callTab: 'वॉइस कॉल',
    welcomeEyebrow: 'स्वागत है',
    welcomeTitle: 'आपकी रिकवरी, हर कदम पर साथ।',
    welcomeBody: 'अपना केयर प्लान देखने और हेल्पलाइन से बात करने के लिए डिस्चार्ज पेपर वाला पेशेंट आईडी दर्ज करें।',
    patientCodeLabel: 'पेशेंट आईडी',
    caregiverToggle: 'मैं परिवार का सदस्य / देखभालकर्ता हूँ',
    caregiverNameLabel: 'आपका नाम',
    signInBtn: 'मेरा प्लान खोलें',
    privacyNote: 'सीधे अस्पताल के केयर प्लान और सुरक्षा नियम इंजन से जुड़ा है।',
    helpPrompt: 'पेशेंट आईडी नहीं पता? डिस्चार्ज पेपर देखें या डेमो मरीज चुनें।',
    companionEyebrow: 'आपका देखभाल साथी',
    careJourney: 'सक्रिय केयर प्लान',
    dayLabel: 'दिन',
    doctorAlertsTitle: 'सक्रिय अलर्ट',
    yourPlan: 'दवाइयां',
    todaysMedicines: 'निर्धारित दवाइयां',
    recentReadings: 'हाल के लक्षण और रीडिंग',
    recentCalls: 'पिछली हेल्पलाइन कॉल्स',
    readyPrompt: 'बोलने के लिए माइक दबाएं या नीचे लिखें',
    holdToTalk: 'वॉइस जांच शुरू करें',
    voiceSubtitle: 'LangChain और क्लिनिकल सुरक्षा नियमों से जुड़ा',
    voiceCheckin: 'वॉइस जांच',
    howCanIHelp: 'आज आपकी तबीयत कैसी है?',
    tryQuestion: 'नीचे दिया विकल्प चुनें या माइक दबाकर बोलें।',
    endAndSave: 'बातचीत समाप्त करें और सारांश सेव करें',
    signOut: 'मरीज बदलें',
    quickWhy: 'मैं ये दवाइयां क्यों ले रहा हूँ?',
    quickDanger: 'मुझे तेज बुखार और बहुत दर्द हो रहा है',
    quickFine: 'आज तबीयत ठीक है और मैंने दवाई ले ली है',
    callTitle: 'वॉइस कॉल हेल्पलाइन',
    enterCaseCall: 'हेल्पलाइन से जुड़ें',
    callSub: 'पेशेंट आईडी या फोन नंबर डालें, या कॉल पर बोलकर पहचान बताने के लिए खाली छोड़ें।',
    callButton: 'हेल्पलाइन कॉल शुरू करें',
    tapToSpeak: 'बोलने के लिए दबाएं',
    listeningCaption: 'मैं सुन रहा हूँ। कृपया साफ बोलें।',
    endCall: 'कॉल काटें',
    emergencyFoot: 'आपातकाल में तुरंत 108 पर कॉल करें।',
  },
}
