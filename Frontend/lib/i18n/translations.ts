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
    caseNumberLabel: string
    pinLabel: string
    caregiverToggle: string
    caregiverNameLabel: string
    signInBtn: string
    privacyNote: string
    helpPrompt: string
    companionEyebrow: string
    careJourney: string
    dayLabel: string
    ofLabel: string
    doctorReplyTitle: string
    listenReply: string
    madeForYou: string
    dailyTipsTitle: string
    yourPlan: string
    todaysMedicines: string
    doneLabel: string
    markTaken: string
    taken: string
    nextVisit: string
    readyPrompt: string
    holdToTalk: string
    wisprSubtitle: string
    voiceCheckin: string
    howCanIHelp: string
    tryQuestion: string
    endAndSave: string
    signOut: string
    quickWhy: string
    quickDanger: string
    quickScope: string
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
    brandTitle: 'Care companion',
    brandSubtitle: 'YOUR DOCTOR, HERE FOR YOU',
    appTab: 'Patient app',
    callTab: 'Voice call',
    welcomeEyebrow: 'WELCOME BACK',
    welcomeTitle: 'Your care, continued.',
    welcomeBody: 'Sign in with your case number and PIN to stay connected with your doctor.',
    caseNumberLabel: 'Case number',
    pinLabel: '4-digit PIN',
    caregiverToggle: "I'm a caregiver helping someone",
    caregiverNameLabel: 'Your name',
    signInBtn: 'Sign in',
    privacyNote: 'Only approved care plans are visible and kept private.',
    helpPrompt: 'Need help? Ask your clinic for your case number and PIN.',
    companionEyebrow: 'YOUR CARE COMPANION',
    careJourney: 'YOUR CARE JOURNEY',
    dayLabel: 'Day',
    ofLabel: 'of',
    doctorReplyTitle: 'REPLY FROM DR. MEHTA',
    listenReply: 'Listen to reply',
    madeForYou: 'PERSONALIZED FOR YOU',
    dailyTipsTitle: 'Your daily care tips',
    yourPlan: 'YOUR PLAN',
    todaysMedicines: "Today's medicines",
    doneLabel: 'done',
    markTaken: 'Mark taken',
    taken: 'Taken',
    nextVisit: 'NEXT APPOINTMENT',
    readyPrompt: 'Tap or hold the mic to speak',
    holdToTalk: 'Hold or tap to talk',
    wisprSubtitle: 'Wispr Flow voice check-in',
    voiceCheckin: 'VOICE CHECK-IN',
    howCanIHelp: 'How can I help today?',
    tryQuestion: 'Tap a quick question below or speak using the microphone.',
    endAndSave: 'End check-in & save summary',
    signOut: 'Switch account',
    quickWhy: 'Why am I taking this tablet?',
    quickDanger: 'I have chest pain',
    quickScope: 'Can I stop my tablet tomorrow?',
    callTitle: 'VOICE CALL MODE',
    enterCaseCall: 'Enter your case number',
    callSub: 'After connecting, everything is spoken aloud—no reading needed.',
    callButton: 'Call my care companion',
    tapToSpeak: 'Tap / hold to speak',
    listeningCaption: 'I am listening. Please speak clearly.',
    endCall: 'End call',
    emergencyFoot: 'For emergencies, call 108 immediately.',
  },
  hi: {
    brandTitle: 'देखभाल साथी',
    brandSubtitle: 'आपका डॉक्टर, हर कदम पर साथ',
    appTab: 'मरीज ऐप',
    callTab: 'वॉइस कॉल',
    welcomeEyebrow: 'स्वागत है',
    welcomeTitle: 'नमस्ते, आपकी देखभाल जारी है।',
    welcomeBody: 'अपने डॉक्टर से जुड़े रहने के लिए केस नंबर और 4 अंकों का PIN दर्ज करें।',
    caseNumberLabel: 'केस नंबर',
    pinLabel: '4 अंकों का PIN',
    caregiverToggle: 'मैं परिवार का सदस्य / देखभालकर्ता हूँ',
    caregiverNameLabel: 'आपका नाम',
    signInBtn: 'साइन इन करें',
    privacyNote: 'आपकी स्वास्थ्य जानकारी सुरक्षित है और केवल डॉक्टर की मंजूरी के बाद दिखती है।',
    helpPrompt: 'मदद चाहिए? अपने क्लिनिक से केस नंबर और PIN पूछें।',
    companionEyebrow: 'आपका देखभाल साथी',
    careJourney: 'आपका देखभाल सफर',
    dayLabel: 'दिन',
    ofLabel: 'में से',
    doctorReplyTitle: 'डॉ. मेहता का जवाब',
    listenReply: 'जवाब सुनें',
    madeForYou: 'आपके लिए खास सुझाव',
    dailyTipsTitle: 'आज के देखभाल सुझाव',
    yourPlan: 'आपकी दवाइयां',
    todaysMedicines: 'आज की दवाइयां',
    doneLabel: 'ली गई',
    markTaken: 'दवा ली',
    taken: 'ली गई',
    nextVisit: 'अगली मुलाकात',
    readyPrompt: 'बोलने के लिए माइक दबाएं',
    holdToTalk: 'बोलने के लिए दबाएं',
    wisprSubtitle: 'Wispr Flow वॉइस जांच',
    voiceCheckin: 'वॉइस जांच',
    howCanIHelp: 'आज मैं आपकी क्या मदद कर सकता हूँ?',
    tryQuestion: 'नीचे दिया सवाल चुनें या माइक दबाकर बोलें।',
    endAndSave: 'बातचीत समाप्त करें और सारांश सेव करें',
    signOut: 'लॉग आउट',
    quickWhy: 'मैं यह गोली क्यों ले रहा हूँ?',
    quickDanger: 'मुझे सीने में दर्द है',
    quickScope: 'क्या मैं कल से गोली बंद कर दूं?',
    callTitle: 'वॉइस कॉल मोड',
    enterCaseCall: 'अपना केस नंबर दर्ज करें',
    callSub: 'कॉल जुड़ने के बाद सब कुछ बोलकर बताया जाएगा।',
    callButton: 'देखभाल साथी को कॉल करें',
    tapToSpeak: 'बोलने के लिए दबाएं',
    listeningCaption: 'मैं सुन रहा हूँ। कृपया बोलें।',
    endCall: 'कॉल काटें',
    emergencyFoot: 'आपातकाल में तुरंत 108 पर कॉल करें।',
  },
}
