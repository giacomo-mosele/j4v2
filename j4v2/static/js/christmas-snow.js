document.addEventListener("DOMContentLoaded", function () {
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const container = document.getElementById("snow-particles");

    if (reducedMotion || !container) {
        return;
    }

    const width = window.innerWidth;
    const particleCount = width < 480 ? 20 : width < 768 ? 35 : 55;

    const fragment = document.createDocumentFragment();
    const snowflakeSymbols = ["❄", "❅", "❆"];

    for (let i = 0; i < particleCount; i++) {
        const flake = document.createElement("span");
        const size = width < 480 ? 10 + Math.random() * 7 : 12 + Math.random() * 9;

        flake.className = "snowflake";
        flake.textContent = snowflakeSymbols[Math.floor(Math.random() * snowflakeSymbols.length)];
        flake.style.setProperty("--left", `${Math.random() * 100}vw`);
        flake.style.setProperty("--size", `${size}px`);
        flake.style.setProperty("--rotation", `${Math.random() * 360}deg`);
        flake.style.setProperty("--spin", `${-180 + Math.random() * 360}deg`);
        flake.style.setProperty("--duration", `${7 + Math.random() * 8}s`);
        flake.style.setProperty("--delay", `${-Math.random() * 15}s`);
        flake.style.setProperty("--drift", `${-35 + Math.random() * 70}px`);

        fragment.appendChild(flake);
    }

    container.appendChild(fragment);
});
