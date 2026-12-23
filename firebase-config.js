
// AI Project Mentor - Firebase Configuration

const firebaseConfig = {
    apiKey: "AIzaSyAywsUPaNzmnLyJNUIBOpjXadJ9Bmhw04o",
    authDomain: "ai-project-mentor-b7ab3.firebaseapp.com",
    projectId: "ai-project-mentor-b7ab3",
    storageBucket: "ai-project-mentor-b7ab3.firebasestorage.app",
    messagingSenderId: "793257641528",
    appId: "1:793257641528:web:6d398a470e60d87eff88cd",
    measurementId: "G-TVSDNQLTN4"
};

// Initialize Firebase only once
if (!firebase.apps.length) {
    firebase.initializeApp(firebaseConfig);
}

// Initialize Firebase Authentication
window.firebaseAuth = firebase.auth();

console.log("Firebase initialized successfully.");
console.log("Firebase Authentication initialized successfully.");
