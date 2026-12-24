"use client";

import { useEffect, useRef } from "react";
import type * as T from "three";

// Hero scene: bags (glowing dots) flow along conveyor arcs from an inbound
// flight node through a hub to outbound flights. Occasionally a bag's arc
// pulses red and it diverts into the "case" node — the product's whole
// premise rendered literally: catch the failing transfer before wheels-up.
export function LandingScene() {
  const host = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = host.current;
    if (!el || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    let dispose = () => {};
    let cancelled = false;

    (async () => {
      const THREE = await import("three");
      if (cancelled || !el.isConnected) return;

      const scene = new THREE.Scene();
      scene.fog = new THREE.Fog(0x07090c, 8, 26);
      const camera = new THREE.PerspectiveCamera(55, el.clientWidth / el.clientHeight, 0.1, 100);
      camera.position.set(0, 2.4, 11);

      const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
      renderer.setSize(el.clientWidth, el.clientHeight);
      renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
      el.appendChild(renderer.domElement);

      // nodes: inbound flight (left), hub (center), two outbound (right), case (below hub)
      const nodes: [number, number, number][] = [
        [-7, 0.4, -2], // inbound
        [0, 0.8, 0],   // hub
        [7, 0.5, -4],  // outbound A
        [7, -0.5, 3],  // outbound B
        [0, -2.2, 2.5] // case node
      ];
      const nodeGeo = new THREE.SphereGeometry(0.16, 16, 16);
      const nodeMat = new THREE.MeshBasicMaterial({ color: 0x5ea2ff });
      const caseMat = new THREE.MeshBasicMaterial({ color: 0xff5560 });
      nodes.forEach(([x, y, z], i) => {
        const m = new THREE.Mesh(nodeGeo, i === 4 ? caseMat : nodeMat);
        m.position.set(x, y, z);
        scene.add(m);
      });

      // arcs: inbound→hub→outbound, and hub→case (the risk detour)
      const mkCurve = (a: number[], b: number[], lift = 1.6) => {
        const va = new THREE.Vector3(...(a as [number, number, number]));
        const vb = new THREE.Vector3(...(b as [number, number, number]));
        const mid = va.clone().lerp(vb, 0.5).add(new THREE.Vector3(0, lift, 0));
        return new THREE.QuadraticBezierCurve3(va, mid, vb);
      };
      const curves = [
        mkCurve(nodes[0], nodes[1]),
        mkCurve(nodes[1], nodes[2]),
        mkCurve(nodes[1], nodes[3], 1.2),
      ];
      const riskCurve = mkCurve(nodes[1], nodes[4], -0.4);
      const lineMat = new THREE.LineBasicMaterial({ color: 0x2a4a7a, transparent: true, opacity: 0.55 });
      for (const c of [...curves, riskCurve]) {
        scene.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(c.getPoints(64)), lineMat));
      }

      // faint grid floor
      const grid = new THREE.GridHelper(30, 30, 0x1a2230, 0x11161f);
      grid.position.y = -3;
      scene.add(grid);

      // bags: instanced dots riding the curves
      const BAGS = 90;
      const bagGeo = new THREE.SphereGeometry(0.055, 8, 8);
      const bagMat = new THREE.MeshBasicMaterial({ color: 0x9ecbff });
      const bags = new THREE.InstancedMesh(bagGeo, bagMat, BAGS);
      scene.add(bags);
      const riskBagGeo = new THREE.SphereGeometry(0.09, 10, 10);
      const riskBag = new THREE.Mesh(riskBagGeo, new THREE.MeshBasicMaterial({ color: 0xff5560 }));
      scene.add(riskBag);

      // per-bag state: which arc, phase offset, speed
      const state = Array.from({ length: BAGS }, (_, i) => ({
        curve: curves[i % curves.length],
        t: (i / BAGS) * 2 % 1,
        speed: 0.10 + ((i * 37) % 10) / 90,
      }));
      const dummy = new THREE.Object3D();

      // the one bag that "fails" — rides inbound→hub, then diverts to case node
      let riskT = 0;

      const clock = new THREE.Clock();
      let raf = 0;
      const tick = () => {
        raf = requestAnimationFrame(tick);
        const dt = Math.min(clock.getDelta(), 0.05);
        const t = clock.elapsedTime;

        state.forEach((s, i) => {
          s.t = (s.t + s.speed * dt) % 1;
          s.curve.getPointAt(s.t, dummy.position);
          dummy.updateMatrix();
          bags.setMatrixAt(i, dummy.matrix);
        });
        bags.instanceMatrix.needsUpdate = true;

        // risk bag: slow loop hub→case, pulse
        riskT = (riskT + dt * 0.12) % 1.6;
        const rt = Math.min(riskT, 1);
        riskCurve.getPointAt(rt, riskBag.position);
        const pulse = 1 + Math.sin(t * 6) * 0.35;
        riskBag.scale.setScalar(rt < 1 ? pulse : 0.001);
        (riskBag.material as T.MeshBasicMaterial).color.setHex(
          Math.sin(t * 6) > 0 ? 0xff5560 : 0xcc2233
        );

        camera.position.x = Math.sin(t * 0.07) * 1.2;
        camera.position.y = 2.4 + Math.sin(t * 0.05) * 0.3;
        camera.lookAt(0, 0.3, 0);
        renderer.render(scene, camera);
      };
      tick();

      const onResize = () => {
        camera.aspect = el.clientWidth / el.clientHeight;
        camera.updateProjectionMatrix();
        renderer.setSize(el.clientWidth, el.clientHeight);
      };
      window.addEventListener("resize", onResize);

      dispose = () => {
        cancelAnimationFrame(raf);
        window.removeEventListener("resize", onResize);
        renderer.dispose();
        scene.traverse((o) => {
          const mesh = o as T.Mesh;
          mesh.geometry?.dispose?.();
          (mesh.material as T.Material | undefined)?.dispose?.();
        });
        el.removeChild(renderer.domElement);
      };
    })();

    return () => { cancelled = true; dispose(); };
  }, []);

  return <div ref={host} className="absolute inset-0 -z-10 opacity-80" aria-hidden />;
}
